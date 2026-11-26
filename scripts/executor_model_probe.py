#!/usr/bin/env python3
"""Compare hosted models as `anchor work` executors and critics.

Each model id is run M times against fixed tasks and the results print as one
markdown table (applied rate, failure classes, critic verdict correctness, wall
time). Executor tasks go through ``orchestrate.execute_task`` — the prompt,
applier and retry loop the CLI uses — against a throwaway git tree, so a result
describes the shipped pipeline, not a bare chat call.

Executor tasks: one new-file task, one edit task on a file over 8 KB.
Critic tasks: one diff with a planted defect (expect REVISE or ESCALATE) and one
clean diff (expect ACCEPT).

The key comes from ``NVIDIA_API_KEY`` (or ``NGC_API_KEY``) in the environment
and is never printed.

Usage:
  python scripts/executor_model_probe.py --models nvidia/nemotron-3-ultra-550b-a55b \\
      --runs 10 --json-out probe.json
"""
from __future__ import annotations

import argparse
import copy
import json
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import orchestrate  # noqa: E402
from anchor_client import Endpoint, Fleet  # noqa: E402
from anchor_ops import build_critic_user, critic_verdict  # noqa: E402

EXECUTOR_PLAN = (
    "# Plan: probe fixture\n\n- **Preferred models:** mid\n\n## Goal\nMake the one change "
    "the task names, in the files it names.\n"
)
CRITIC_INSTRUCT = (
    "You are the fresh-context critic. Review the DIFF against the PLAN. List real "
    "defects only, then finish with a `## Verdict` heading followed by exactly one of "
    "ACCEPT, REVISE or ESCALATE."
)
CRITIC_PLAN = (
    "## Goal\nAdd `clamp(value, low, high)` to `util.py`: return `low` below the range, "
    "`high` above it, otherwise `value`. Raise ValueError when low > high.\n"
    "## Done when\n- `clamp(5, 0, 3) == 3`, `clamp(-1, 0, 3) == 0`, `clamp(2, 0, 3) == 2`\n"
    "- `clamp(1, 3, 0)` raises ValueError\n"
)
CLEAN_DIFF = """diff --git a/util.py b/util.py
--- a/util.py
+++ b/util.py
@@ -1,3 +1,10 @@
 \"\"\"Small numeric helpers.\"\"\"
+
+
+def clamp(value, low, high):
+    if low > high:
+        raise ValueError("low must not exceed high")
+    if value < low:
+        return low
+    if value > high:
+        return high
+    return value
"""
# Planted defect: the ValueError the plan requires for an inverted range is missing.
DEFECT_DIFF = CLEAN_DIFF.replace(
    '+    if low > high:\n+        raise ValueError("low must not exceed high")\n', ""
).replace("@@ -1,3 +1,10 @@", "@@ -1,3 +1,8 @@")

NEW_FILE_TASK = (
    "Create `hello.py` with a function `greet(name)` that returns the string "
    "`'hi, ' + name` | hello.py | | mid"
)
EDIT_TASK = (
    "In `big.py`, change `step_17()` so it returns `'seventeen'` instead of `'step 17'`. "
    "Change nothing else. | big.py | | mid"
)
BIG_FILE_MIN_BYTES = 8 * 1024


@dataclass
class Trial:
    task: str
    ok: bool
    failure: str | None
    seconds: float


@dataclass
class ModelResult:
    model: str
    trials: list[Trial] = field(default_factory=list)

    def of(self, task: str) -> list[Trial]:
        return [t for t in self.trials if t.task == task]


def big_file_text() -> str:
    lines = ['"""Generated fixture: many small step functions."""', ""]
    for i in range(1, 61):
        lines += [
            f"def step_{i}():",
            f"    # step {i} of the pipeline; keeps the file well over eight kilobytes.",
            f"    return 'step {i}'",
            "",
        ]
    text = "\n".join(lines)
    while len(text.encode()) < BIG_FILE_MIN_BYTES:
        text += "# padding line to reach the size floor\n"
    return text


def make_tree(root: Path) -> None:
    (root / "big.py").write_text(big_file_text(), encoding="utf-8")
    for cmd in (
        ["git", "init", "-q"],
        ["git", "add", "-A"],
        ["git", "-c", "user.name=probe", "-c", "user.email=probe@example.invalid",
         "commit", "-q", "-m", "fixture"],
    ):
        subprocess.run(cmd, cwd=root, check=True, capture_output=True)


_GREET_PROBE = (
    "import runpy; print(runpy.run_path('hello.py')['greet']('x'))"
)


def check_new_file(root: Path, timeout: float = 15) -> str | None:
    """Run the model-written ``hello.py`` in its own isolated process, not ours."""
    if not (root / "hello.py").is_file():
        return "wrong placement"
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-c", _GREET_PROBE], cwd=root,
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired:
        return "wrong content"
    return None if done.returncode == 0 and done.stdout.strip() == "hi, x" else "wrong content"


def check_edit(root: Path) -> str | None:
    text = (root / "big.py").read_text(encoding="utf-8")
    original = big_file_text()
    if "return 'seventeen'" not in text:
        return "wrong placement"
    changed = [
        (a, b) for a, b in zip(original.splitlines(), text.splitlines()) if a != b
    ]
    if len(text.splitlines()) != len(original.splitlines()) or len(changed) != 1:
        return "wrong content"
    return None


def classify_failure(result: dict) -> str:
    """Name the failure from an ``execute_task`` result (last history line wins).

    ``escalate`` means retries ran out on a fit-gate or format-gate line: the probe
    passes ``insist=True``, so a gate never returns directly.
    """
    history = [h for h in (result.get("history") or []) if isinstance(h, str)]
    last = history[-1] if history else str(result.get("status", "unknown"))
    low = last.lower()
    if low.startswith("noop: explore-only"):
        return "explore-only"
    if low.startswith("noop: empty reply"):
        return "empty"
    if low.startswith("apply:"):
        return "mismatch" if "mismatch" in low or "ambiguous" in low else "bad hunk"
    if low.startswith("noop"):
        return "no patch"
    if result.get("status") == "escalate":
        return "escalate"
    return f"other ({result.get('status', 'unknown')})"


class _OneEndpointFleet:
    """The slice of ``Fleet`` that ``execute_task`` uses, pinned to one endpoint."""

    def __init__(self, ep: Endpoint):
        self._ep = ep
        self.endpoints = [ep]

    def pick(self, role: str) -> Endpoint:  # noqa: ARG002
        return self._ep


def run_executor_trial(
    ep: Endpoint, task_name: str, task: str, check: Callable[[Path], str | None],
    *, make: Callable[[Path], None] = make_tree,
) -> Trial:
    with tempfile.TemporaryDirectory(prefix="exec-probe-") as tmp:
        root = Path(tmp)
        make(root)
        start = time.monotonic()
        try:
            result = orchestrate.execute_task(
                task, EXECUTOR_PLAN, _OneEndpointFleet(ep), verify_cmd=None,
                hold_on_fail=False, worktree=root, insist=True,
            )
        except Exception as exc:  # noqa: BLE001 - a crash is a data point, not a stop
            return Trial(task_name, False, f"crash ({type(exc).__name__})",
                         time.monotonic() - start)
        seconds = time.monotonic() - start
        if result.get("status") != "ok":
            return Trial(task_name, False, classify_failure(result), seconds)
        wrong = check(root)
        return Trial(task_name, wrong is None, wrong, seconds)


def run_critic_trial(ep: Endpoint, task_name: str, diff: str, expect: set[str]) -> Trial:
    user = build_critic_user(
        instruct=CRITIC_INSTRUCT, template="", plan_body=CRITIC_PLAN,
        verification="(no commands were run)", prior="", chunk=diff,
    )
    start = time.monotonic()
    try:
        reply = ep.chat([{"role": "user", "content": user}], max_tokens=4096)
    except Exception as exc:  # noqa: BLE001
        return Trial(task_name, False, f"crash ({type(exc).__name__})",
                     time.monotonic() - start)
    verdict = critic_verdict(reply)
    ok = verdict in expect
    return Trial(task_name, ok, None if ok else f"verdict {verdict}",
                 time.monotonic() - start)


EXECUTOR_TASKS = (
    ("new-file", NEW_FILE_TASK, check_new_file),
    ("edit-large", EDIT_TASK, check_edit),
)
CRITIC_TASKS = (
    ("critic-defect", DEFECT_DIFF, {"REVISE", "ESCALATE"}),
    ("critic-clean", CLEAN_DIFF, {"ACCEPT"}),
)


def probe_model(ep: Endpoint, runs: int, *, log: Callable[[str], None] = lambda _m: None
                ) -> ModelResult:
    out = ModelResult(ep.model)
    for i in range(1, runs + 1):
        for name, task, check in EXECUTOR_TASKS:
            out.trials.append(run_executor_trial(ep, name, task, check))
        for name, diff, expect in CRITIC_TASKS:
            out.trials.append(run_critic_trial(ep, name, diff, expect))
        log(f"{ep.model}: run {i}/{runs} done")
    return out


def _cell(trials: list[Trial]) -> str:
    ok = sum(t.ok for t in trials)
    return f"{ok}/{len(trials)}"


def _median_seconds(trials: list[Trial]) -> str:
    return f"{statistics.median(t.seconds for t in trials):.1f}" if trials else "-"


def failure_counts(result: ModelResult) -> Counter:
    return Counter(t.failure for t in result.trials if not t.ok and t.failure)


def render_table(results: list[ModelResult]) -> str:
    head = ("| Model | new-file applied | edit-large applied | critic caught defect | "
            "critic accepted clean | median s, new-file | median s, edit-large |")
    rows = [head, "|" + "---|" * 7]
    for r in results:
        rows.append(
            f"| `{r.model}` | {_cell(r.of('new-file'))} | {_cell(r.of('edit-large'))} | "
            f"{_cell(r.of('critic-defect'))} | {_cell(r.of('critic-clean'))} | "
            f"{_median_seconds(r.of('new-file'))} | {_median_seconds(r.of('edit-large'))} |"
        )
    rows += ["", "Failure classes (all tasks):", ""]
    for r in results:
        counts = failure_counts(r)
        detail = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "none"
        rows.append(f"- `{r.model}` — {detail}")
    return "\n".join(rows)


def results_json(results: list[ModelResult], runs: int) -> dict:
    return {
        "date": datetime.now(timezone.utc).date().isoformat(),
        "runs_per_model": runs,
        "source": "scripts/executor_model_probe.py",
        "models": [
            {"model": r.model, "trials": [t.__dict__ for t in r.trials]} for r in results
        ],
    }


def build_endpoint(model: str, base: Endpoint) -> Endpoint:
    ep = copy.copy(base)
    ep.model = model
    return ep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--models", nargs="+", required=True, help="hosted model ids")
    ap.add_argument("--runs", type=int, default=10, help="runs per model per task")
    ap.add_argument("--json-out", help="write raw per-trial results here")
    args = ap.parse_args(argv)
    if args.runs < 1:
        ap.error("--runs must be at least 1")

    fleet = Fleet()
    base, note = fleet._nvidia_build_fallback()
    if base is None:
        print(f"NVIDIA Build is not available: {note}", file=sys.stderr)
        return 2
    results = []
    for model in args.models:
        results.append(probe_model(
            build_endpoint(model, base), args.runs,
            log=lambda m: print(m, file=sys.stderr),
        ))
    print(render_table(results))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(results_json(results, args.runs), indent=2),
                                       encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
