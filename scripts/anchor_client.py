"""Shared client for the Anchor fleet: endpoint registry + model-quirk handling.

Every endpoint is OpenAI-compatible. Quirks are applied here so callers stay
model-agnostic. Supported quirk keys (set per endpoint in endpoints.yaml):

  system_role: fold_into_user   no system slot (Gemma 3) or system prompt discouraged
                                (DeepSeek-R1 distills) — system text folds into the
                                first user turn
  think_toggle: qwen3|nemotron  hybrid-reasoning switch (/think suffix vs
                                'detailed thinking on/off' system line)
  strip_think: true             remove <think>...</think> from output (implied by
                                think_toggle)
  system_suffix: <line>         per-model guardrail appended to the system text
                                (Gemma's BLOCKED rule, R1's LOW-CONFIDENCE rule)
  temperature / temperature_thinking      default sampling override per mode
                                (e.g. Mistral 0.15; Nemotron thinking-off 0)
  sampling / sampling_thinking: {...}     extra sampling params merged into the
                                request (top_p, top_k, ...); temperature wins
  max_context: <n>              serving context ceiling. Prompt (estimated) plus
                                completion must fit it: the completion is cut to
                                the room left, and a request with less than
                                MIN_REPLY_TOKENS of room is not sent
                                (RequestOverBudget). A remote endpoint that
                                declares none gets DEFAULT_REMOTE_MAX_CONTEXT
  min_completion_tokens: <n>    floor for max_tokens (thinking locals often burn
                                a small budget on reasoning and leave content="");
                                keep it well below max_context, or every request
                                that needs the floor is refused
  stream: true                  stream the reply (server-sent events), so a long
                                generation keeps the connection busy instead of
                                sitting silent until the read timeout; the
                                call's timeout still bounds the whole reply
  openai_think: true|false      Ollama opt-in only — when the key is present,
                                send OpenAI-body `think` matching thinking=.
                                On HTTP 400, drop the field and cache on the
                                Endpoint so later calls skip re-probing
  reasoning_effort: low|medium|high|xhigh
                                Grok-family dial; sent as reasoning_effort on
                                the OpenAI-compatible request body

Endpoints also carry an optional top-level ``local: true|false`` (not a quirk) —
whether this endpoint runs on hardware the operator powers. It is what the site
inference-load governor caps (see ``inference_load.py``); when unset, locality is
inferred from the base URL. Cloud tiers are never local, so a load policy can
never silently block them.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
import yaml

try:
    from inference_load import endpoint_is_local
except ImportError:  # standalone copy of this file, without the load governor
    endpoint_is_local = None


class EmptyAssistantText(RuntimeError):
    """HTTP 200 but no usable assistant ``content`` (silent empty string).

    Thinking locals (Qwen3 via Ollama) sometimes put tokens only in
    ``message.reasoning`` / burn ``max_tokens`` on thinking. Callers must not
    treat that as a successful empty reply — raise instead of returning "".
    """


class RequestOverBudget(RuntimeError):
    """The request does not fit the endpoint's limit, so it was never sent.

    Status ``failed-budget``: a sizing error on Anchor's side, never a model
    failure or a timeout.
    """


def project_root_from(start: Path | None = None) -> Path:
    """Resolve the project (or Anchor) root from a scripts/MCP file path.

    Supports:
    - source tree: ``<root>/scripts/*.py``, ``<root>/mcp/<name>/server.py``
    - scaffold: ``<root>/.anchor/scripts/*.py``, ``<root>/.anchor/mcp/<name>/server.py``
    """
    p = (start or Path(__file__)).resolve()
    if p.is_file():
        p = p.parent
    # .anchor/scripts → project root
    if p.name == "scripts" and p.parent.name == ".anchor":
        return p.parent.parent
    # .anchor/mcp/<server> → project root
    if p.parent.name == "mcp" and p.parent.parent.name == ".anchor":
        return p.parent.parent.parent
    # source / legacy: scripts/ → root
    if p.name == "scripts":
        return p.parent
    # source / legacy: mcp/<server> → root
    if p.parent.name == "mcp":
        return p.parent.parent
    # walk for markers
    for cur in [p, *p.parents]:
        if cur.name == ".anchor":
            return cur.parent
        if (cur / ".plans").is_dir() or (cur / ".anchor-manifest.json").is_file():
            return cur
        if (cur / "anchor" / "ANCHOR.md").is_file() or (cur / ".anchor" / "ANCHOR.md").is_file():
            return cur
        if (cur / "scripts" / "anchor_client.py").is_file() and (cur / "mcp").is_dir():
            return cur  # Anchor source tree
    return p


REPO_ROOT = project_root_from()
DEFAULT_REGISTRY = Path(__file__).resolve().parent / "endpoints.yaml"
THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL)
_THINK_CAPTURE = re.compile(r"<think>(.*?)</think>", re.DOTALL)
_reasoning_log_warned = False


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


# Size accounting for the request limit. Fewer chars per token means more
# estimated tokens: prose runs ~4 chars/token, code and JSON ~3-3.5, so 3 keeps
# the estimate at or above the real count for what Anchor sends. Over-estimating
# costs an early trim; under-estimating, a request the server rejects or sits on.
CHARS_PER_TOKEN = 3
# A remote endpoint that declares no max_context is held to this, not left
# unlimited. Conservative on purpose: no model card was checked for it.
DEFAULT_REMOTE_MAX_CONTEXT = 32_768
# Less room than this (or than the endpoint's min_completion_tokens) for the
# reply and the request is refused, not sent.
MIN_REPLY_TOKENS = 1024
# Per-message framing (role, separators) the chars do not show.
MESSAGE_OVERHEAD_TOKENS = 4


def estimate_tokens(text: str) -> int:
    """Conservative token estimate for *text* (chars / CHARS_PER_TOKEN, rounded up)."""
    return len(text) // CHARS_PER_TOKEN + 1


def messages_tokens(messages: list[dict]) -> int:
    """Estimated prompt tokens for a chat request's *messages*."""
    return sum(estimate_tokens(str(m.get("content") or "")) + MESSAGE_OVERHEAD_TOKENS
               for m in messages)


def request_limit(ep) -> int | None:
    """Tokens one request to *ep* may use, prompt and completion together.

    The endpoint's ``max_context`` quirk when it is a positive integer; else
    ``DEFAULT_REMOTE_MAX_CONTEXT`` for a remote endpoint. ``None`` only for a
    local endpoint that declares none: the operator runs it and knows its size.
    """
    raw = (getattr(ep, "quirks", None) or {}).get("max_context")
    try:
        declared = int(raw) if raw not in (None, "") else 0
    except (TypeError, ValueError):
        declared = 0
    if declared > 0:
        return declared
    if getattr(ep, "is_local", False):
        return None
    return DEFAULT_REMOTE_MAX_CONTEXT


def reply_tokens(ep, max_tokens: int) -> int:
    """Completion budget a call to *ep* asking for *max_tokens* would request.

    Raised to ``min_completion_tokens`` (thinking locals burn a small budget on
    reasoning and leave content empty), then capped at ``max_context``. The
    prompt's share of the limit is taken off later, in ``Endpoint.chat``.
    """
    quirks = getattr(ep, "quirks", None) or {}
    floor = quirks.get("min_completion_tokens")
    if floor:
        max_tokens = max(max_tokens, int(floor))
    ceiling = quirks.get("max_context")
    if ceiling:
        max_tokens = min(max_tokens, int(ceiling))
    return max_tokens


def reply_reserve(ep, max_tokens: int) -> int:
    """Reply tokens to hold back when sizing a prompt for *ep*.

    The full reply budget, but never more than half the request limit, so a
    small-context endpoint still takes a prompt; ``Endpoint.chat`` then gives
    the reply whatever room the prompt left.
    """
    reply = reply_tokens(ep, max_tokens)
    limit = request_limit(ep)
    return reply if limit is None else min(reply, limit // 2)


_request_log_warned = False


def request_log_path() -> Path | None:
    """JSONL file that gets one line per chat request, or None when off.

    Default: ``<cwd>/var/fleet-metrics/requests.jsonl``, beside the outcomes
    ledger. ``ANCHOR_REQUEST_LOG`` overrides the path; an empty value disables.
    ``ANCHOR_NO_REQUEST_LOG`` also disables.
    """
    if _env_flag("ANCHOR_NO_REQUEST_LOG"):
        return None
    raw = os.environ.get("ANCHOR_REQUEST_LOG")
    if raw is not None:
        return Path(raw.strip()) if raw.strip() else None
    return Path.cwd() / "var" / "fleet-metrics" / "requests.jsonl"


def append_request_log(record: dict, *, path: Path | None = None) -> Path | None:
    """Append one request's size/duration/outcome record. Fail-open, warns once."""
    global _request_log_warned
    dest = path if path is not None else request_log_path()
    if dest is None:
        return None
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        return dest
    except OSError as exc:
        if not _request_log_warned:
            print(f"anchor: request log write failed ({dest}): {exc}", file=sys.stderr)
            _request_log_warned = True
        return None


def format_call(call: dict | None) -> str:
    """One-line summary of a request record, for transcripts and stderr."""
    if not call:
        return ""
    parts = [f"prompt_chars={call.get('prompt_chars')}",
             f"prompt_tokens~{call.get('prompt_tokens')}",
             f"max_tokens={call.get('max_tokens')}",
             f"limit={call.get('limit')}",
             f"elapsed={call.get('elapsed_s')}s",
             f"outcome={call.get('outcome')}"]
    if len(call.get("http_attempts") or []) > 1:
        parts.append("attempts=" + ",".join(call["http_attempts"]))
    if call.get("stream"):
        parts.append("stream")
    return " ".join(parts)


def reasoning_log_dir() -> Path | None:
    """Directory for per-call reasoning logs, or None when logging is off.

    Default: ``<cwd>/var/log`` (gitignored via ``var/``). ``ANCHOR_LOG_DIR``
    overrides the path; an empty value disables. ``ANCHOR_NO_REASONING_LOG``
    also disables.
    """
    if _env_flag("ANCHOR_NO_REASONING_LOG"):
        return None
    raw = os.environ.get("ANCHOR_LOG_DIR")
    if raw is not None:
        s = raw.strip()
        if not s:
            return None
        return Path(s)
    return Path.cwd() / "var" / "log"


def extract_think_blocks(text: str) -> str:
    parts = _THINK_CAPTURE.findall(text or "")
    return "\n".join(p.strip() for p in parts if p.strip())


def _message_sizes(messages: list[dict]) -> str:
    bits = []
    last_user = ""
    for m in messages or []:
        role = m.get("role") or "?"
        content = m.get("content") or ""
        bits.append(f"{role}:{len(str(content))}")
        if role == "user":
            last_user = str(content)
    digest = hashlib.sha256(last_user.encode("utf-8")).hexdigest()[:12] if last_user else "-"
    return " ".join(bits) + f" last_user_sha256={digest}"


def format_reasoning_record(
    *,
    endpoint: str,
    model: str,
    finish_reason: object,
    usage: dict | None,
    content: str,
    reasoning: str,
    think_blocks: str,
    messages: list[dict],
    include_prompts: bool,
) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    usage = usage or {}
    usage_s = (
        f"{usage.get('prompt_tokens', '-')}/"
        f"{usage.get('completion_tokens', '-')}/"
        f"{usage.get('total_tokens', '-')}"
    )
    lines = [
        f"--- {now} endpoint={endpoint} model={model} "
        f"finish_reason={finish_reason!r} usage={usage_s} ---",
        f"messages: {_message_sizes(messages)}",
    ]
    if include_prompts:
        for m in messages or []:
            role = m.get("role") or "?"
            body = str(m.get("content") or "")
            lines.append(f"prompt[{role}]:")
            lines.append(body)
    if think_blocks:
        lines.append("think:")
        lines.append(think_blocks)
    if reasoning:
        lines.append("reasoning:")
        lines.append(reasoning)
    if not think_blocks and not reasoning:
        lines.append("no reasoning field")
    lines.append("")
    return "\n".join(lines) + "\n"


def append_reasoning_log(record: str, *, log_dir: Path | None = None) -> Path | None:
    """Append one call's record. Fail-open: IO errors print once to stderr."""
    global _reasoning_log_warned
    dest = log_dir if log_dir is not None else reasoning_log_dir()
    if dest is None:
        return None
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = dest / f"reasoning-{day}.log"
    try:
        dest.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(record)
        return path
    except OSError as exc:
        if not _reasoning_log_warned:
            print(f"anchor: reasoning log write failed ({path}): {exc}", file=sys.stderr)
            _reasoning_log_warned = True
        return None
# Fleet Authorization: first present wins. NVIDIA_API_KEY is the Build inference
# key; NGC_API_KEY is a NIM-pull fallback (may lack inference scope).
API_KEY_ENV = ("ANCHOR_API_KEY", "NVIDIA_API_KEY", "NGC_API_KEY")


def primary_checkout_root(start: Path) -> Path | None:
    """Primary git worktree directory for *start*.

    Linked worktrees do not copy gitignored files. ``git rev-parse
    --git-common-dir`` is the shared ``.git``; its parent is the checkout
    that holds ``.env`` and ``var/endpoints.local.yaml``.
    """
    try:
        r = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    raw = r.stdout.strip()
    if not raw:
        return None
    common = Path(raw)
    if not common.is_absolute():
        common = (Path(start) / common).resolve()
    else:
        common = common.resolve()
    if common.name != ".git":
        return None
    return common.parent


def primary_checkout_env(start: Path) -> Path | None:
    """``.env`` next to the primary git worktree for *start*."""
    root = primary_checkout_root(start)
    if root is None:
        return None
    env = root / ".env"
    return env if env.is_file() else None


def load_dotenv(path: Path | None = None) -> Path | None:
    """Load ``KEY=VALUE`` from a gitignored ``.env`` into ``os.environ``.

    Already-exported variables win (setdefault). Returns the first path that
    existed, or None. Never prints values. Default search: cwd, then
    ``REPO_ROOT``, then the primary git checkout (so a linked worktree still
    sees the main tree's ``.env``).
    """
    candidates: list[Path] = []
    if path is not None:
        candidates.append(Path(path))
    else:
        candidates.extend((Path.cwd() / ".env", REPO_ROOT / ".env"))
        for start in (Path.cwd(), REPO_ROOT):
            extra = primary_checkout_env(start)
            if extra is not None:
                candidates.append(extra)
    loaded: Path | None = None
    seen: set[Path] = set()
    for raw_path in candidates:
        p = raw_path.resolve()
        if p in seen or not p.is_file():
            continue
        seen.add(p)
        if loaded is None:
            loaded = p
        for line in p.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            if s.startswith("export "):
                s = s[7:].strip()
            key, _, val = s.partition("=")
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            if key and key not in os.environ:
                os.environ[key] = val
    return loaded


def request_api_key(env: dict[str, str] | None = None) -> tuple[str | None, str | None]:
    """``(key, env_var_name)`` for the Authorization header; never logs the key."""
    source = env if env is not None else os.environ
    for name in API_KEY_ENV:
        value = source.get(name)
        if value:
            return value, name
    return None, None

MAX_RETRIES = 2  # matches the Anchor stop condition elsewhere: retry twice, then surface the failure
RETRY_BACKOFF_SECONDS = 1.0


def _post_with_retry(url: str, *, json: dict, headers: dict, timeout: int,
                     stream: bool = False,
                     attempts: list[str] | None = None) -> requests.Response:
    """POST with a couple of short retries for transient connection errors / 5xx.

    The swarm tier in particular is CPU-bound and flaky under load, so a bare
    single-shot request is too brittle to trust. A read timeout is not retried:
    the endpoint accepted the request and then sat on it for the whole timeout,
    and asking it again only repeats that wait. The caller moves on instead.
    *stream* leaves the body unread for :func:`_read_stream`. Each HTTP
    attempt's outcome (``http-<code>``, ``timeout``, ``transport``) is appended
    to *attempts* when given, so retries show in the request log.
    """
    extra = {"stream": True} if stream else {}
    last_exc: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = requests.post(url, json=json, headers=headers,
                                 timeout=(min(CONNECT_TIMEOUT_S, timeout), timeout), **extra)
        except requests.exceptions.ReadTimeout:
            if attempts is not None:
                attempts.append("timeout")
            raise
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            if attempts is not None:
                attempts.append("transport")
            last_exc = exc
        else:
            if attempts is not None:
                attempts.append(f"http-{resp.status_code}")
            if resp.status_code < 500:
                return resp
            last_exc = requests.exceptions.HTTPError(f"{resp.status_code} from {url}", response=resp)
        if attempt < MAX_RETRIES:
            time.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
    raise last_exc


def _read_stream(resp, *, deadline: float) -> dict:
    """Collect an OpenAI-style server-sent-event reply into a non-streamed body.

    Each read waits at most the request timeout, and *deadline* (monotonic)
    bounds the whole reply: past it the stream is closed and ``ReadTimeout``
    raised, as a non-streamed call would have.
    """
    content: list[str] = []
    reasoning: list[str] = []
    finish = None
    usage = None
    try:
        for raw in resp.iter_lines():
            if time.monotonic() > deadline:
                raise requests.exceptions.ReadTimeout("streamed reply exceeded the call timeout")
            line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw or "")
            if not line.startswith("data:"):
                continue
            data = line[len("data:"):].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if chunk.get("error"):
                raise requests.exceptions.HTTPError(f"error in stream: {chunk['error']}")
            if isinstance(chunk.get("usage"), dict):
                usage = chunk["usage"]
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                content.append(delta.get("content") or "")
                reasoning.append(delta.get("reasoning_content") or delta.get("reasoning") or "")
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
    finally:
        resp.close()
    return {"choices": [{"message": {"content": "".join(content),
                                     "reasoning": "".join(reasoning)},
                         "finish_reason": finish}],
            "usage": usage}


class RegistryConflict(ValueError):
    """Duplicate endpoint ``name:`` or alias across the merged registry."""


def overlay_paths(project_root: Path | None = None) -> list[Path]:
    """Machine-local overlay files (home, primary checkout ``var/``, then *root*).

    A linked git worktree used as ``overlay_root`` (orchestrate ``--worktree``)
    usually has no ``var/endpoints.local.yaml``. Load the primary checkout's
    overlay as well so nicks like ``lightning`` still resolve. A worktree-local
    overlay, when present, is last and wins the merge.
    """
    found: list[Path] = []
    seen: set[Path] = set()

    def _add(path: Path) -> None:
        try:
            resolved = path.resolve()
        except OSError:
            return
        if resolved in seen or not path.is_file():
            return
        seen.add(resolved)
        found.append(path)

    cfg = Path(os.environ.get("ANCHOR_CONFIG_DIR") or (Path.home() / ".config/anchor"))
    _add(cfg / "endpoints.local.yaml")
    root = Path(project_root) if project_root is not None else Path.cwd()
    primary = primary_checkout_root(root)
    if primary is not None:
        _add(primary / "var" / "endpoints.local.yaml")
    _add(root / "var" / "endpoints.local.yaml")
    return found


def endpoint_from_mapping(row: dict) -> Endpoint:
    """Build an ``Endpoint`` from a registry YAML mapping (unknown keys dropped)."""
    aliases = row.get("aliases") or []
    if isinstance(aliases, str):
        aliases = [aliases]
    return Endpoint(
        name=str(row["name"]),
        tier=str(row.get("tier") or "executor"),
        base_url=str(row.get("base_url") or ""),
        model=str(row.get("model") or row["name"]),
        quirks=dict(row.get("quirks") or {}),
        local=row.get("local"),
        aliases=[str(a) for a in aliases if str(a).strip()],
        machine=(str(row["machine"]) if row.get("machine") not in (None, "") else None),
        effort=(str(row["effort"]).strip().lower() if row.get("effort") not in (None, "") else None),
    )


def _merge_endpoint_rows(base: list[dict], overlay: list[dict]) -> list[dict]:
    by_name: dict[str, dict] = {}
    order: list[str] = []
    for row in base:
        name = row.get("name")
        if not name:
            continue
        by_name[str(name)] = dict(row)
        order.append(str(name))
    for row in overlay:
        name = row.get("name")
        if not name:
            continue
        name = str(name)
        if name in by_name:
            cur = by_name[name]
            extra = row.get("aliases") or []
            if isinstance(extra, str):
                extra = [extra]
            aliases = list(cur.get("aliases") or [])
            if isinstance(aliases, str):
                aliases = [aliases]
            for a in extra:
                if a not in aliases:
                    aliases.append(a)
            cur["aliases"] = aliases
            if row.get("machine") not in (None, ""):
                cur["machine"] = row["machine"]
            if row.get("effort") not in (None, ""):
                cur["effort"] = row["effort"]
            for key, val in row.items():
                if key in {"name", "aliases", "machine", "effort"} or val is None:
                    continue
                cur[key] = val
        else:
            by_name[name] = dict(row)
            order.append(name)
    return [by_name[n] for n in order]


def load_endpoint_rows(
    registry_path: str | Path,
    overlays: list[Path] | tuple[Path, ...] = (),
) -> list[dict]:
    data = yaml.safe_load(Path(registry_path).read_text(encoding="utf-8")) or {}
    rows = list(data.get("endpoints") or [])
    for ov in overlays:
        path = Path(ov)
        if not path.is_file():
            continue
        extra = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        rows = _merge_endpoint_rows(rows, list(extra.get("endpoints") or []))
    return rows


def build_alias_index(endpoints: list[Endpoint]) -> dict[str, Endpoint]:
    idx: dict[str, Endpoint] = {}
    for ep in endpoints:
        keys = [ep.name, *ep.aliases]
        for key in keys:
            if not key:
                continue
            prev = idx.get(key)
            if prev is not None and prev.name != ep.name:
                raise RegistryConflict(
                    f"alias {key!r} maps to both {prev.name!r} and {ep.name!r}"
                )
            idx[key] = ep
    return idx


def write_endpoint_nick(
    overlay: Path,
    *,
    alias: str,
    endpoint: str,
    machine: str | None = None,
    effort: str | None = None,
    registry_path: str | Path | None = None,
    overlays: list[Path] | None = None,
) -> Endpoint:
    """Record *alias* on *endpoint* in *overlay* only (never the shared registry)."""
    alias = str(alias).strip()
    if not alias:
        raise RegistryConflict("nickname is empty")
    extra = list(overlays) if overlays is not None else []
    overlay_p = Path(overlay)
    if overlay_p.is_file():
        seen = {p.resolve() for p in extra}
        if overlay_p.resolve() not in seen:
            extra.append(overlay_p)
    fleet = Fleet(
        registry_path or DEFAULT_REGISTRY,
        overlays=extra,
        probe_health=False,
    )
    try:
        canon = fleet.lookup(endpoint)
    except LookupError as exc:
        raise RegistryConflict(str(exc)) from exc
    if alias != canon.name:
        hit = fleet._by_key.get(alias)
        if hit is not None and hit.name != canon.name:
            raise RegistryConflict(
                f"alias {alias!r} already maps to {hit.name!r}"
            )
    overlay = Path(overlay)
    overlay.parent.mkdir(parents=True, exist_ok=True)
    data: dict = {}
    if overlay.is_file():
        data = yaml.safe_load(overlay.read_text(encoding="utf-8")) or {}
    rows = list(data.get("endpoints") or [])
    found = False
    for row in rows:
        if row.get("name") == canon.name:
            aliases = list(row.get("aliases") or [])
            if isinstance(aliases, str):
                aliases = [aliases]
            if alias not in aliases and alias != canon.name:
                aliases.append(alias)
            row["aliases"] = aliases
            if machine is not None:
                row["machine"] = machine
            if effort is not None:
                row["effort"] = str(effort).strip().lower()
            found = True
            break
    if not found:
        row = {"name": canon.name, "aliases": []}
        if alias != canon.name:
            row["aliases"] = [alias]
        if machine is not None:
            row["machine"] = machine
        if effort is not None:
            row["effort"] = str(effort).strip().lower()
        rows.append(row)
    data["endpoints"] = rows
    overlay.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    merged = Fleet(
        registry_path or DEFAULT_REGISTRY,
        overlays=[*(overlays or []), overlay],
        probe_health=False,
    )
    return merged.lookup(canon.name)


@dataclass
class Endpoint:
    name: str
    tier: str
    base_url: str
    model: str
    quirks: dict = field(default_factory=dict)
    # Set after a 400 on body `think` so later calls (and budget retries) skip it.
    _think_unsupported: bool = field(default=False, init=False, repr=False)
    local: bool | None = None
    aliases: list[str] = field(default_factory=list)
    machine: str | None = None
    effort: str | None = None
    # The latest request's size/duration/outcome record (see append_request_log).
    last_call: dict | None = field(default=None, init=False, repr=False)

    @property
    def is_local(self) -> bool:
        """Does this endpoint run on hardware the operator powers?

        Explicit ``local:`` in the registry wins; otherwise the base URL decides
        (loopback / private ranges / ``.local``-style hostnames). Only local
        endpoints are subject to the site inference-load cap.
        """
        if endpoint_is_local is None:  # standalone copy without the governor
            return bool(self.local) if self.local is not None else False
        # One implementation of "is this local", so a value like `local: "false"`
        # cannot mean different things to work_once and to the MCP.
        return endpoint_is_local({"local": self.local, "base_url": self.base_url})

    def chat(self, messages: list[dict], *, thinking: bool = False,
             temperature: float | None = None, max_tokens: int = 4096,
             timeout: int | None = None, _budget_retry: bool = False) -> str:
        if timeout is None:
            timeout = endpoint_timeout(self)
        msgs = [dict(m) for m in messages]

        # Registry-driven guardrail line(s) a model needs to behave (Gemma's BLOCKED
        # rule, R1's LOW-CONFIDENCE budget rule, ...). Applied before any folding so
        # the guardrail rides along whatever the template quirks do next.
        suffix = self.quirks.get("system_suffix")
        if suffix:
            for m in msgs:
                if m["role"] == "system":
                    m["content"] += "\n" + suffix
                    break
            else:
                msgs.insert(0, {"role": "system", "content": suffix})

        # Gemma-style: no system role — fold system text into first user turn.
        # (Also DeepSeek-R1 distills: official guidance is no system prompt at all.)
        if self.quirks.get("system_role") == "fold_into_user":
            sys_parts = [m["content"] for m in msgs if m["role"] == "system"]
            msgs = [m for m in msgs if m["role"] != "system"]
            if sys_parts and msgs:
                msgs[0]["content"] = "\n\n---\n\n".join(sys_parts + [msgs[0]["content"]])

        # Thinking toggles.
        toggle = self.quirks.get("think_toggle")
        if toggle == "qwen3" and msgs:
            msgs[-1]["content"] += " /think" if thinking else " /no_think"
        elif toggle == "nemotron":
            line = f"detailed thinking {'on' if thinking else 'off'}"
            if msgs and msgs[0]["role"] == "system":
                msgs[0]["content"] = f"{line}\n{msgs[0]['content']}"
            else:
                msgs.insert(0, {"role": "system", "content": line})

        # Sampling: caller-explicit > per-endpoint quirk > Anchor defaults.
        if temperature is None:
            temperature = self.quirks.get(
                "temperature_thinking" if thinking else "temperature",
                0.6 if thinking else 0.2)
        # Never greedy while thinking — Qwen3 and the R1 distills both document
        # repetition loops under greedy decoding in reasoning mode.
        if thinking and temperature <= 0:
            temperature = 0.6

        floor = self.quirks.get("min_completion_tokens")
        ceiling = self.quirks.get("max_context")
        max_tokens = reply_tokens(self, max_tokens)

        # Context firewall: prompt plus completion must fit the request limit,
        # checked here so no caller can send past it. The completion gives way
        # first; a prompt that leaves under MIN_REPLY_TOKENS is not sent.
        prompt_chars = sum(len(str(m.get("content") or "")) for m in msgs)
        prompt_tokens = messages_tokens(msgs)
        limit = request_limit(self)
        stream = bool(self.quirks.get("stream"))
        call = {"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "endpoint": self.name, "model": self.model,
                "prompt_chars": prompt_chars, "prompt_tokens": prompt_tokens,
                "max_tokens": max_tokens, "limit": limit, "stream": stream,
                "elapsed_s": 0.0, "outcome": None}
        if limit is not None and prompt_tokens + max_tokens > limit:
            room = limit - prompt_tokens
            # A reply cut below min_completion_tokens is the empty reply that
            # floor exists to prevent: refuse rather than spend the call.
            if room < min(max_tokens, max(MIN_REPLY_TOKENS, int(floor or 0))):
                call["outcome"] = "failed-budget"
                self._record(call)
                cause = ""
                if floor and int(floor) >= limit:
                    # No prompt can fit: name the row's misconfiguration, not the prompt.
                    cause = (f"; min_completion_tokens ({int(floor)}) is not below the "
                             f"request limit ({limit}) — lower it or declare max_context")
                raise RequestOverBudget(
                    f"failed-budget: {self.name}: prompt ~{prompt_tokens} tokens leaves "
                    f"{max(room, 0)} of the {limit}-token limit for the reply; not sent"
                    f"{cause}")
            max_tokens = room
            call["max_tokens"] = max_tokens
            call["reply_cut"] = True

        headers = {}
        api_key, _src = request_api_key()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload = {"model": self.model, "messages": msgs,
                   "temperature": temperature, "max_tokens": max_tokens}
        # Extra per-endpoint sampling params (top_p, top_k, ...), e.g. Qwen3 thinking
        # wants top_p 0.95 / top_k 20. The resolved temperature above always wins.
        extra = self.quirks.get("sampling_thinking" if thinking else "sampling")
        if extra:
            payload = {**extra, **payload}
        # Grok-family reasoning dial (4.5/4.6). xhigh is 4.6-only at the API.
        reff = self.quirks.get("reasoning_effort") or self.effort
        if reff:
            payload["reasoning_effort"] = str(reff).strip().lower()
        # Ollama OpenAI extension: body `think` mirrors the call flag when the
        # quirk key is present (Ollama opt-in). Skip once a prior 400 cached
        # that this endpoint rejects the field.
        send_think = "openai_think" in self.quirks and not self._think_unsupported
        if send_think:
            payload["think"] = bool(thinking)

        if stream:
            payload["stream"] = True

        url = f"{self.base_url.rstrip('/')}/chat/completions"
        stream_kw = {"stream": True} if stream else {}
        attempts: list[str] = []
        call["http_attempts"] = attempts
        started = time.monotonic()
        try:
            resp = _post_with_retry(url, json=payload, headers=headers, timeout=timeout,
                                    attempts=attempts, **stream_kw)
            # Feature-detect: non-Ollama servers may 400 on unknown `think`.
            if send_think and resp.status_code == 400 and "think" in payload:
                self._think_unsupported = True
                resp.close()
                payload = {k: v for k, v in payload.items() if k != "think"}
                resp = _post_with_retry(url, json=payload, headers=headers, timeout=timeout,
                                        attempts=attempts, **stream_kw)
            resp.raise_for_status()
            body = (_read_stream(resp, deadline=started + timeout) if stream
                    else resp.json())
            choice = body["choices"][0]
        except requests.exceptions.Timeout:
            call["outcome"] = "timeout"
            raise
        except requests.exceptions.HTTPError as exc:
            status = getattr(exc.response, "status_code", None)
            call["outcome"] = f"http-{status}" if status else "http-error"
            raise
        except requests.exceptions.RequestException:
            call["outcome"] = "transport"
            raise
        except Exception:
            call["outcome"] = "error"
            raise
        finally:
            call["elapsed_s"] = round(time.monotonic() - started, 3)
            if call["outcome"] is not None:
                self._record(call)
        call["finish_reason"] = choice.get("finish_reason")
        if isinstance(body.get("usage"), dict):
            call["usage"] = body["usage"]
        message = choice.get("message") or {}
        raw_text = message.get("content") or ""
        reasoning_field = (
            message.get("reasoning") or message.get("thinking") or ""
        )
        think_blocks = extract_think_blocks(raw_text)
        append_reasoning_log(
            format_reasoning_record(
                endpoint=self.name,
                model=self.model,
                finish_reason=choice.get("finish_reason"),
                usage=body.get("usage") if isinstance(body.get("usage"), dict) else None,
                content=raw_text,
                reasoning=str(reasoning_field),
                think_blocks=think_blocks,
                messages=msgs,
                include_prompts=_env_flag("ANCHOR_LOG_PROMPTS"),
            )
        )
        text = raw_text
        if self.quirks.get("strip_think") or toggle:
            text = THINK_RE.sub("", text)
        text = text.strip()
        call["outcome"] = "ok" if text else "empty"
        self._record(call)
        if text:
            return text

        # Empty content after a 200 is never silent success. Prefer one recovery
        # attempt (think-off + higher budget) over returning chain-of-thought.
        reasoning = reasoning_field
        finish = choice.get("finish_reason")
        if not _budget_retry:
            bump = max(max_tokens * 2, int(floor or 0), 256)
            if ceiling:
                bump = min(bump, int(ceiling))
            if limit is not None:
                bump = min(bump, limit - prompt_tokens)  # what the retry would really get
            # Retry only if something changes: a bigger budget or thinking off.
            if bump > max_tokens or thinking:
                return self.chat(
                    messages,
                    thinking=False,
                    temperature=temperature,
                    max_tokens=bump,
                    timeout=timeout,
                    _budget_retry=True,
                )
        detail = f"finish_reason={finish!r}"
        if reasoning:
            detail += f", reasoning_chars={len(str(reasoning))}"
        raise EmptyAssistantText(
            f"{self.name}: empty assistant content after HTTP 200 ({detail}); "
            "refusing silent empty string (raise max_tokens / check think-off)"
        )

    def _record(self, call: dict) -> None:
        self.last_call = dict(call)
        append_request_log(call)


HEALTH_TIMEOUT_S = 3.0
CONNECT_TIMEOUT_S = 10  # chat connect; the read timeout stays the endpoint's own
DEFAULT_CHAT_TIMEOUT_S = 600


def endpoint_timeout(ep) -> int:
    """Chat timeout in seconds: the endpoint's ``timeout`` quirk, else 600."""
    raw = (getattr(ep, "quirks", None) or {}).get("timeout")
    return int(raw) if raw is not None else DEFAULT_CHAT_TIMEOUT_S
NVIDIA_BUILD_ENDPOINT_NAME = "nvidia-build"


def _truthy_env(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def endpoint_reachable(ep: Endpoint, *, timeout: float = HEALTH_TIMEOUT_S) -> bool:
    """Cheap GET ``{base_url}/models``. Unreachable or non-2xx is False."""
    url = ep.base_url.rstrip("/") + "/models"
    try:
        resp = requests.get(url, timeout=timeout)
    except requests.RequestException:
        return False
    return resp.status_code == 200


def operator_priority(effort: str | None) -> tuple[str | None, list[str]]:
    """``(level, tokens)`` the operator saved for *effort* with config.sh.

    ``(None, [])`` unless that level has its own list: the flat
    ``MODEL_PRIORITY`` never reorders the fleet.
    """
    if effort is None:
        return None, []
    try:
        import plan_select
    except ImportError:  # standalone copy of this client
        return None, []
    cfg = Path(os.environ.get("ANCHOR_CONFIG_DIR") or (Path.home() / ".config/anchor"))
    try:
        text = (cfg / "defaults").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None, []
    values: dict[str, str] = {}
    for line in text.splitlines():
        key, sep, val = line.strip().partition("=")
        if sep and not key.startswith("#"):
            values[key.strip()] = val.strip()
    level = plan_select.priority_level(effort)
    tokens = plan_select.effort_priority_lists(values).get(level or "")
    return (level, tokens) if tokens else (None, [])


def _is_nim_endpoint(ep: Endpoint) -> bool:
    host = (urlparse(ep.base_url).hostname or "").lower()
    return host.endswith(".nvidia.com") or ep.model.lower().startswith("nvidia/")


def _model_matches(ep: Endpoint, wanted: str, *, family: bool) -> bool:
    """Is *wanted* this endpoint's name, alias or model (or, for *family*, its family)?"""
    model = ep.model.lower()
    base = model.rsplit("/", 1)[-1]
    if wanted in {ep.name.lower(), model, base, *(a.lower() for a in ep.aliases)}:
        return True
    # "qwen3" covers "qwen3-32b" and "qwen3:8b", not "qwen3.5".
    return family and base.startswith(wanted) and base[len(wanted):][:1] in {"-", ":", "_"}


def resolve_priority_token(token: str, endpoints: list[Endpoint]) -> list[Endpoint] | None:
    """Registry endpoints a model-priority token names.

    ``None`` when the fleet cannot call that provider at all (``claude``,
    ``grok``, ``gemini``, ...); an empty list when nothing registered matches.
    """
    provider, _, model = token.strip().lower().partition(":")
    if provider == "nim":
        found = [e for e in endpoints if _is_nim_endpoint(e)]
    elif provider == "local":
        found = [e for e in endpoints if e.is_local]
    else:
        return None
    if model:
        found = [e for e in found if _model_matches(e, model, family=provider == "local")]
    return found


class Fleet:
    def __init__(
        self,
        registry_path: str | Path = DEFAULT_REGISTRY,
        *,
        prefer_local: bool | None = None,
        probe_health: bool = True,
        overlays: list[Path] | None = None,
        overlay_root: Path | None = None,
    ):
        path = Path(registry_path)
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        ovs = overlays if overlays is not None else overlay_paths(overlay_root) if overlay_root is not None else []
        rows = load_endpoint_rows(path, ovs)
        self.endpoints = [endpoint_from_mapping(e) for e in rows]
        self._by_key = build_alias_index(self.endpoints)
        self.roles: dict[str, list[str]] = data.get("roles", {})
        self._rr: dict[str, int] = {}
        self._health: dict[str, bool] = {}
        if prefer_local is None:
            prefer_local = _truthy_env("ANCHOR_PREFER_LOCAL")
        self.prefer_local = bool(prefer_local)
        self.probe_health = probe_health
        self._noted: set[str] = set()
        self._preferred_build: tuple[Endpoint | None, str] | None = None

    def lookup(self, name: str) -> Endpoint:
        """Resolve a canonical ``name:`` or an overlay alias."""
        ep = self._by_key.get(name)
        if ep is None:
            raise LookupError(f"endpoint {name!r} not found in the registry")
        return ep

    def by_tier(self, tier: str) -> list[Endpoint]:
        return [e for e in self.endpoints if e.tier == tier]

    def _is_healthy(self, ep: Endpoint) -> bool:
        if not self.probe_health:
            return True
        cached = self._health.get(ep.name)
        if cached is not None:
            return cached
        ok = endpoint_reachable(ep)
        self._health[ep.name] = ok
        return ok

    def _note(self, message: str) -> None:
        if message not in self._noted:
            self._noted.add(message)
            print(f"[fleet] {message}", file=sys.stderr)

    def ranks_effort(self, effort: str | None) -> bool:
        """Does the operator's own list for *effort* rank a usable executor now?"""
        return bool(self._preferred("executor", effort))

    def _preferred(self, role: str, effort: str | None) -> list[list[Endpoint]]:
        """Healthy endpoints the operator's list ranks first, one group per token.

        Only endpoints this role may already use: its tiers, plus NVIDIA Build
        for a ``nim`` token when the registry has no NIM endpoint at all.
        """
        level, tokens = operator_priority(effort)
        allowed: list[Endpoint] = []
        for tier in self.roles.get(role, []):
            allowed.extend(self.by_tier(tier))
        groups: list[list[Endpoint]] = []
        seen: set[str] = set()
        for token in tokens:
            skip = f"priority ({level}, {role}): skipped {token}"
            registered = resolve_priority_token(token, self.endpoints)
            if registered is None:
                self._note(f"{skip} — the fleet cannot call this provider")
                continue
            names = {e.name for e in registered}
            usable = [e for e in allowed if e.name in names]
            healthy = [e for e in usable if self._is_healthy(e)]
            provider, _, model = token.partition(":")
            if (
                provider == "nim"
                and not self.prefer_local
                and not any(_is_nim_endpoint(e) for e in self.endpoints)
            ):
                if self._preferred_build is None:
                    self._preferred_build = self._nvidia_build_fallback()
                fb, why = self._preferred_build
                if fb is not None and (not model or _model_matches(fb, model, family=False)):
                    healthy = [fb]
                    self._note(f"priority ({level}, {role}): NVIDIA Build for {token} — {why}")
            fresh = [e for e in healthy if e.name not in seen]
            if fresh:
                seen.update(e.name for e in fresh)
                groups.append(fresh)
            elif not healthy:
                reason = "unreachable" if usable else "no matching endpoint for this role"
                self._note(f"{skip} — {reason}")
        return groups

    def pick(self, role: str, effort: str | None = None) -> Endpoint:
        """First *reachable* endpoint for a role, round-robin within the tier.

        With *effort* and a saved list for that level, the first listed token with
        a reachable endpoint wins; otherwise the role's tier order applies.

        Unreachable LAN rows are skipped (connect timeout ~``HEALTH_TIMEOUT_S``).
        When none remain and NVIDIA Build is configured+reachable, return a
        hosted Build endpoint — unless ``prefer_local`` / ``ANCHOR_PREFER_LOCAL``.
        """
        preferred = self._preferred(role, effort)
        if preferred:
            # Round-robin stays inside one tier, as without a preference.
            group = [e for e in preferred[0] if e.tier == preferred[0][0].tier]
            key = f"preferred:{role}:{effort}"
            i = self._rr.get(key, 0)
            self._rr[key] = (i + 1) % len(group)
            return group[i % len(group)]
        skipped: list[str] = []
        for tier in self.roles.get(role, []):
            candidates = self.by_tier(tier)
            healthy = []
            for ep in candidates:
                if self._is_healthy(ep):
                    healthy.append(ep)
                else:
                    skipped.append(ep.name)
            if not healthy:
                continue
            i = self._rr.get(tier, 0)
            self._rr[tier] = (i + 1) % len(healthy)
            return healthy[i % len(healthy)]
        build_note = "not tried (prefer_local)"
        if not self.prefer_local:
            fb, build_note = self._nvidia_build_fallback()
            if fb is not None:
                skipped_s = ", ".join(skipped) if skipped else "none"
                print(
                    f"[fleet] using NVIDIA Build ({fb.base_url}) — {build_note}; "
                    f"LAN skipped: {skipped_s}",
                    file=sys.stderr,
                )
                return fb
        raise LookupError(
            f"No healthy endpoint for role '{role}' "
            f"(tiers tried: {self.roles.get(role)}; "
            f"skipped unreachable: {skipped or 'none'}; "
            f"NVIDIA Build: {build_note})"
        )

    def executor_candidates(self, effort: str | None = None) -> list[Endpoint]:
        """Healthy executor-role endpoints, unique by name.

        The operator's list for *effort* first, then role-tier order.
        """
        found = [ep for group in self._preferred("executor", effort) for ep in group]
        seen = {ep.name for ep in found}
        for tier in self.roles.get("executor", []):
            for ep in self.by_tier(tier):
                if ep.name in seen:
                    continue
                if not self._is_healthy(ep):
                    continue
                seen.add(ep.name)
                found.append(ep)
        if not found and not self.prefer_local:
            fb, _ = self._nvidia_build_fallback()
            if fb is not None:
                found.append(fb)
        return found

    def _nvidia_build_fallback(self) -> tuple[Endpoint | None, str]:
        try:
            import nvidia_build_probe as nbp
        except ImportError:
            return None, "nvidia_build_probe missing"
        probe = nbp.probe_build()
        backend = nbp.preferred_backend(probe, prefer_local=self.prefer_local)
        if backend != "build":
            return None, nbp.explain(probe, backend, prefer_local=self.prefer_local)
        model = nbp.choose_build_model(nbp.list_build_model_ids(probe))
        if model in nbp.RETIRED_BUILD_MODELS or model.endswith(
            "llama-3.3-nemotron-super-49b-v1"
        ):
            model = nbp.DEFAULT_BUILD_MODEL
        tier, rated = nbp.build_model_tier(model)
        ep = Endpoint(
            name=NVIDIA_BUILD_ENDPOINT_NAME,
            tier=tier,
            base_url=nbp.BUILD_BASE_URL,
            model=model,
            # max_context: the conservative remote default, declared so the
            # limit is visible; no model card was checked for this model.
            # stream: hosted Nemotron can sit silent past the read timeout on
            # a long non-streamed generation.
            quirks={"think_toggle": "nemotron", "temperature": 0,
                    "max_context": DEFAULT_REMOTE_MAX_CONTEXT, "stream": True},
            local=False,
        )
        note = (
            f"key from {probe.key_source}, reachable, model={model}, tier={tier}"
            + ("" if rated else " (unrated model: treated as small until rated)")
        )
        return ep, note


def resolve_doctrine_path(rel: str, root: Path | None = None) -> Path:
    """Resolve a doctrine/template path under *root* (default: REPO_ROOT).

    Accepts ``anchor/...`` or ``.anchor/...``. Tries the given form first, then
    the alternate prefix so both the Anchor source tree (``anchor/``) and
    scaffolded projects (``.anchor/``) work.
    """
    base = root if root is not None else REPO_ROOT
    rel_n = rel.replace("\\", "/")
    if rel_n.startswith("./"):
        rel_n = rel_n[2:]
    candidates = [base / rel_n]
    if rel_n.startswith("anchor/"):
        candidates.append(base / (".anchor/" + rel_n[len("anchor/") :]))
    elif rel_n.startswith(".anchor/"):
        candidates.append(base / ("anchor/" + rel_n[len(".anchor/") :]))
    for path in candidates:
        if path.is_file():
            return path
    tried = ", ".join(str(c) for c in candidates)
    raise FileNotFoundError(f"Doctrine file not found (tried: {tried})")


def load_prompt(rel: str) -> str:
    """Load a prompt/template, e.g. 'anchor/system-prompts/mythos-core.md'."""
    return resolve_doctrine_path(rel).read_text(encoding="utf-8")


REQUIRED_FOOTER = ("## Result", "## How to verify")


def has_required_footer(text: str) -> bool:
    return all(h in text for h in REQUIRED_FOOTER)
