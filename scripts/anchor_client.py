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
  max_context: <n>              serving context ceiling; completion tokens are
                                capped to it
  min_completion_tokens: <n>    floor for max_tokens (thinking locals often burn
                                a small budget on reasoning and leave content="")
  openai_think: true|false      Ollama opt-in only — when the key is present,
                                send OpenAI-body `think` matching thinking=.
                                On HTTP 400, drop the field and cache on the
                                Endpoint so later calls skip re-probing
  reasoning_effort: low|medium|high|xhigh
                                Grok-family dial; sent as reasoning_effort on
                                the OpenAI-compatible request body
  typed_judgments: true         opt this endpoint into typed judgments (see
                                ``ANCHOR_TYPED_JUDGMENTS`` below): judgment call
                                sites (router classification, the delegated
                                critic verdict, the model-fleet ``judge`` tool)
                                may then ask this endpoint for a structured
                                (JSON-schema) answer instead of a free-form
                                chat completion

Endpoints also carry an optional top-level ``local: true|false`` (not a quirk) —
whether this endpoint runs on hardware the operator powers. It is what the site
inference-load governor caps (see ``inference_load.py``); when unset, locality is
inferred from the base URL. Cloud tiers are never local, so a load policy can
never silently block them.

Typed judgments (opt-in, never required): ``ANCHOR_TYPED_JUDGMENTS=1`` (or a
``typed_judgments: true`` quirk on one endpoint) lets a judgment call site —
anywhere the harness would otherwise spend a free-form chat completion on an
answer that is really a typed decision — ask for a structured answer instead, via
``response_format`` JSON schema plus a small ``max_tokens``. With the flag off
and the quirk absent, every request body is byte-for-byte what it was before:
``Endpoint.chat`` only adds ``response_format`` when a caller passes one, and no
caller does unless the opt-in is on. ``Endpoint.judge`` / ``judge_choice`` are the
typed entry points; they raise ``TypedJudgmentError`` on an answer that does not
parse or validate, so callers can fail closed to the free-form path.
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


class TypedJudgmentError(RuntimeError):
    """A typed judgment came back unparseable or off-schema.

    Raised by ``Endpoint.judge`` / ``judge_choice``; callers treat it as
    "the typed answer is unusable" and fail closed to the free-form path.
    """


def typed_judgments_enabled(ep: Endpoint | None = None) -> bool:
    """Is the typed-judgments opt-in on for *ep* (or globally)?

    ``ANCHOR_TYPED_JUDGMENTS`` set truthy turns it on everywhere; an endpoint
    can opt in on its own with the ``typed_judgments: true`` quirk. Default off:
    with neither set, no request body changes anywhere.
    """
    if _env_flag("ANCHOR_TYPED_JUDGMENTS"):
        return True
    quirks = getattr(ep, "quirks", None) or {}
    return bool(quirks.get("typed_judgments"))


def choice_schema(choices: list[str] | tuple[str, ...], *, key: str = "answer") -> dict:
    """Strict JSON schema for a single-choice typed answer: ``{"<key>": <enum>}``."""
    return {
        "type": "object",
        "properties": {key: {"type": "string", "enum": [str(c) for c in choices]}},
        "required": [key],
        "additionalProperties": False,
    }


def _validate_judgment(schema: dict, data: object, *, path: str = "$") -> None:
    """Validate *data* against the subset of JSON Schema ``judge`` builds.

    Supports ``type: object`` with ``properties`` / ``required`` and
    ``type: string`` with ``enum`` — exactly what :func:`choice_schema` and the
    critic-verdict schema use, nothing more. Anything else is a schema bug and
    raises, so a future schema shape fails loudly instead of passing silently.
    """
    stype = schema.get("type")
    if stype == "object":
        if not isinstance(data, dict):
            raise TypedJudgmentError(f"{path}: expected object, got {type(data).__name__}")
        props = schema.get("properties") or {}
        for req in schema.get("required") or []:
            if req not in data:
                raise TypedJudgmentError(f"{path}: missing required key {req!r}")
        for key, sub in props.items():
            if key in data:
                _validate_judgment(sub, data[key], path=f"{path}.{key}")
        return
    if stype == "string":
        if not isinstance(data, str):
            raise TypedJudgmentError(f"{path}: expected string, got {type(data).__name__}")
        enum = schema.get("enum")
        if enum is not None and data not in enum:
            raise TypedJudgmentError(f"{path}: {data!r} not in enum {enum!r}")
        return
    raise TypedJudgmentError(f"{path}: unsupported schema type {stype!r}")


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


def _post_with_retry(url: str, *, json: dict, headers: dict, timeout: int) -> requests.Response:
    """POST with a couple of short retries for transient connection errors / 5xx.

    The swarm tier in particular is CPU-bound and flaky under load, so a bare
    single-shot request is too brittle to trust.
    """
    last_exc: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = requests.post(url, json=json, headers=headers, timeout=timeout)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            last_exc = exc
        else:
            if resp.status_code < 500:
                return resp
            last_exc = requests.exceptions.HTTPError(f"{resp.status_code} from {url}", response=resp)
        if attempt < MAX_RETRIES:
            time.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
    raise last_exc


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
             timeout: int | None = None, _budget_retry: bool = False,
             _response_format: dict | None = None) -> str:
        """One chat completion. ``_response_format`` is None on every existing
        path — the request body then has no ``response_format`` key at all; only
        the opt-in typed-judgment entry points (``judge`` / ``judge_choice``) set it."""
        if timeout is None:
            raw = self.quirks.get("timeout")
            timeout = int(raw) if raw is not None else 600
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

        # Thinking locals often burn a small max_tokens on reasoning and leave
        # content empty — floor before the context ceiling clamp.
        floor = self.quirks.get("min_completion_tokens")
        if floor:
            max_tokens = max(max_tokens, int(floor))

        # An endpoint's max_context is a hard serving ceiling; never request a
        # completion larger than the context that has to hold it.
        ceiling = self.quirks.get("max_context")
        if ceiling:
            max_tokens = min(max_tokens, int(ceiling))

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
        # Structured output for typed judgments (opt-in only; see judge()).
        if _response_format is not None:
            payload["response_format"] = _response_format

        url = f"{self.base_url.rstrip('/')}/chat/completions"
        resp = _post_with_retry(url, json=payload, headers=headers, timeout=timeout)
        # Feature-detect: non-Ollama servers may 400 on unknown `think`.
        if send_think and resp.status_code == 400 and "think" in payload:
            self._think_unsupported = True
            payload = {k: v for k, v in payload.items() if k != "think"}
            resp = _post_with_retry(url, json=payload, headers=headers, timeout=timeout)
        resp.raise_for_status()
        body = resp.json()
        choice = body["choices"][0]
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
            if bump > max_tokens or thinking:
                return self.chat(
                    messages,
                    thinking=False,
                    temperature=temperature,
                    max_tokens=bump,
                    timeout=timeout,
                    _budget_retry=True,
                    _response_format=_response_format,
                )
        detail = f"finish_reason={finish!r}"
        if reasoning:
            detail += f", reasoning_chars={len(str(reasoning))}"
        raise EmptyAssistantText(
            f"{self.name}: empty assistant content after HTTP 200 ({detail}); "
            "refusing silent empty string (raise max_tokens / check think-off)"
        )

    def judge(self, messages: list[dict], *, name: str, schema: dict,
              thinking: bool = False, max_tokens: int = 256,
              timeout: int | None = None) -> dict:
        """One typed judgment: a chat completion constrained to *schema*.

        Sends ``response_format`` JSON schema (strict) with a small default
        ``max_tokens`` — the answer is a typed decision, not prose, so it costs
        a handful of tokens instead of a free-form completion. Returns the
        parsed, validated object. Raises ``TypedJudgmentError`` when the reply
        does not parse or violates the schema, so callers can fail closed to
        the free-form ``chat`` path. ``EmptyAssistantText`` propagates as usual.
        """
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": name, "strict": True, "schema": schema},
        }
        raw = self.chat(
            messages, thinking=thinking, max_tokens=max_tokens,
            timeout=timeout, _response_format=response_format,
        )
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError) as exc:
            raise TypedJudgmentError(
                f"{self.name}: typed judgment {name!r} is not valid JSON: {exc}; "
                f"raw={raw[:200]!r}"
            ) from exc
        # Some servers answer a single-choice schema with the bare enum string
        # instead of the object; accept it when it is one of the choices.
        if isinstance(data, str) and schema.get("type") == "object":
            props = schema.get("properties") or {}
            if len(props) == 1:
                key, sub = next(iter(props.items()))
                if sub.get("type") == "string" and data in (sub.get("enum") or []):
                    data = {key: data}
        _validate_judgment(schema, data)
        return data

    def judge_choice(self, messages: list[dict], *, choices: list[str] | tuple[str, ...],
                     name: str = "judgment", key: str = "answer",
                     thinking: bool = False, max_tokens: int = 64,
                     timeout: int | None = None) -> str:
        """Typed single-choice judgment: returns the chosen string.

        The schema constrains the answer to ``choices``; anything else raises
        ``TypedJudgmentError`` so the caller can fail closed to ``chat``.
        """
        schema = choice_schema(choices, key=key)
        data = self.judge(messages, name=name, schema=schema,
                          thinking=thinking, max_tokens=max_tokens, timeout=timeout)
        return str(data[key])


HEALTH_TIMEOUT_S = 3.0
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
        ep = Endpoint(
            name=NVIDIA_BUILD_ENDPOINT_NAME,
            tier="reasoner",
            base_url=nbp.BUILD_BASE_URL,
            model=model,
            quirks={"think_toggle": "nemotron", "temperature": 0},
            local=False,
        )
        note = (
            f"key from {probe.key_source}, reachable, model={model}"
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
