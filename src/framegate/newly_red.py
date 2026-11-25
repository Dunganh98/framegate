"""Existing tests that are red at the final gate.

The final regression run records them (out/<feature>/red_tests.json): `new` passed before
the task and fail now, `before` failed then already, `unknown` could not be told. "Before"
is the regression baseline where one was recorded; else the red tests run once more on the
task's start commit in a temporary worktree (attribute). A new one and an unknown one are a
final-gate item without a default. One from before is not the task's: a line in the final
summary and an entry of the deferred-work list.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from typing import Any

from framegate import defaults, task_base, unrunnable
from framegate.adapters import python_start
from framegate.adapters.base import CheckResult, LanguageAdapter, TestRun
from framegate.adapters.python_start import ABSENT, FAILED, PASSED
from framegate.config import Config
from framegate.deferred import Item
from framegate.state import GitError, git, log_event

FILE = "red_tests.json"
#: the label of the final repair's parked item (Orchestrator.repair_final_src)
REPAIR_LABEL = "final gate fixes"
HEAD = "existing test(s) that passed before the task fail now"
UNKNOWN_HEAD = "red existing test(s) not attributed (before the task: not known)"
SHOWN = 10
#: out/<feature>/<this>: what the red tests did on the task's start commit
START_FILE = "red_at_start.json"
LEFT_OUT = "red before the task, left out"


def clear(cfg: Config, feature: str) -> None:
    (cfg.feature_out(feature) / FILE).unlink(missing_ok=True)


def record(
    cfg: Config,
    feature: str,
    new: list[str],
    before: list[str],
    unknown: Mapping[str, str] | None = None,
) -> None:
    path = cfg.feature_out(feature) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"new": sorted(new), "before": sorted(before), "unknown": dict(unknown or {})}
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


def _json(cfg: Config, feature: str, name: str) -> dict[str, Any]:
    try:
        data = json.loads((cfg.feature_out(feature) / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read(cfg: Config, feature: str) -> tuple[list[str], list[str]]:
    """(newly red, red before the task) of the last final regression run."""
    data = _json(cfg, feature, FILE)
    return [str(x) for x in data.get("new") or []], [str(x) for x in data.get("before") or []]


def unknown(cfg: Config, feature: str) -> list[str]:
    found = _json(cfg, feature, FILE).get("unknown")
    return [f"{n} ({why})" for n, why in found.items()] if isinstance(found, dict) else []


def recorded(cfg: Config, feature: str) -> dict[str, list[str]]:
    new, before = read(cfg, feature)
    return {"newly_red": new, "red_before": before, "red_unknown": unknown(cfg, feature)}


@dataclasses.dataclass
class Attribution:
    new: list[str] = dataclasses.field(default_factory=list)
    before: list[str] = dataclasses.field(default_factory=list)
    unknown: dict[str, str] = dataclasses.field(default_factory=dict)


def _at_start(
    adapter: LanguageAdapter, feature: str, start: str | None, names: list[str]
) -> dict[str, str] | None:
    cfg = adapter.cfg
    if adapter.name != "python":
        return None
    if start is None:
        return dict.fromkeys(names, "the task's start commit is not known")
    try:
        commit = git(cfg, "rev-parse", f"{start}^{{commit}}").strip()
        kept = _json(cfg, feature, START_FILE)
        seen = dict(kept.get("outcomes") or {}) if kept.get("commit") == commit else {}
        todo = [n for n in names if n not in seen]
        if todo:
            with task_base.scratch(cfg, commit) as tree:
                found = python_start.outcomes_at(adapter, tree, todo, cfg.regression_timeout)
            if found is None:
                return None
            seen.update({n: o for n, o in found.items() if o in (PASSED, FAILED, ABSENT)})
            path = cfg.feature_out(feature) / START_FILE
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"commit": commit, "outcomes": seen}), encoding="utf-8")
            seen.update(found)
        return {n: seen.get(n) or "did not run on the start commit" for n in names}
    except (GitError, OSError) as e:
        return dict.fromkeys(names, f"no run on the start commit: {str(e)[:200]}")


def attribute(
    adapter: LanguageAdapter, feature: str, start: str | None, red: list[str]
) -> Attribution:
    names = sorted({n for n in red if not unrunnable.entry_of(adapter.cfg, n)})
    if not names:
        return Attribution()
    found = _at_start(adapter, feature, start, names)
    if found is None:
        return Attribution()
    out = Attribution(
        new=[n for n in names if found[n] == PASSED],
        before=[n for n in names if found[n] == FAILED],
        unknown={n: o for n, o in found.items() if o not in (PASSED, FAILED, ABSENT)},
    )
    said = {PASSED: "newly red", FAILED: "red before", ABSENT: "not a test at the start"}
    outcomes = {n: said.get(o, f"not attributed: {o}") for n, o in found.items()}
    log_event(adapter.cfg, feature, "red_attribution", start=start, outcomes=outcomes)
    return out


def sorted_out(
    adapter: LanguageAdapter,
    feature: str,
    run: TestRun,
    red: list[str],
    known: set[str] | frozenset[str] = frozenset(),
) -> tuple[TestRun, list[str]]:
    from framegate import gates

    cfg = adapter.cfg
    rest = [n for n in red if n not in known]
    if gates.baseline_recorded(cfg, feature):
        record(cfg, feature, rest, [n for n in red if n in known])
        return run, []
    own = gates.later_step_tests(adapter, feature, []) if rest else []
    theirs = [n for n in rest if not gates.is_test_at(n, own)]
    got = attribute(adapter, feature, gates.base_ref(adapter, feature), theirs)
    record(cfg, feature, got.new, got.before, got.unknown)
    return without(run, got.before), got.before


def noted(res: CheckResult, old: list[str]) -> CheckResult:
    if old:
        res.summary = "; ".join(x for x in (f"{LEFT_OUT}: {len(old)}", res.summary) if x)
    return res


def without(run: TestRun, names: list[str]) -> TestRun:
    if not names or run.cases is None:
        return run
    off = set(names)
    cases = [dataclasses.replace(c, outcome="skipped") if c.name in off else c for c in run.cases]
    red = any(c.outcome in ("failed", "error") for c in cases)
    status = "passed" if run.status == "failed" and not red else run.status
    return dataclasses.replace(run, status=status, cases=cases)


def _listed(names: list[str]) -> str:
    more = f" and {len(names) - SHOWN} more" if len(names) > SHOWN else ""
    return ", ".join(names[:SHOWN]) + more


def _heads(names: list[str], unsure: list[str]) -> str:
    parts = [(names, HEAD), (unsure, UNKNOWN_HEAD)]
    return ". ".join(f"{len(x)} {head}: {_listed(x)}" for x, head in parts if x)


def parked_ask(names: list[str], unsure: list[str] | None = None) -> str:
    """The end of the final repair's parked item while a new red test is left."""
    if not names and not unsure:
        return ""
    return (
        f" {_heads(names, unsure or [])}. A: leave it parked: the task ends with "
        "the test(s) red (no change) / B: redo it with your answer (the words after the "
        f"letter; 'approved' applies what it proposes). {defaults.NO_DEFAULT}"
    )


def question(names: list[str], unsure: list[str] | None = None) -> str:
    """The final-gate item when no parked item stands for the red tests."""
    return (
        f"{_heads(names, unsure or [])}. A: finish with the test(s) red (no change) "
        "/ B: one more repair run by the implementer, then the final checks again. "
        f"{defaults.NO_DEFAULT}"
    )


def is_question(item: str) -> bool:
    return (HEAD in item or UNKNOWN_HEAD in item) and defaults.NO_DEFAULT in item


def section(before: list[str]) -> list[str]:
    """The generated section of final_summary.md and final_facts.md ([] = none)."""
    if not before:
        return []
    return [
        f"## Tests red before the task: {len(before)}",
        "",
        *(f"- {n}" for n in before),
        "",
        "They failed before the task and fail now: not held against this task. "
        "Suggested follow-up: one bug-fix task for them (on the deferred-work list).",
    ]


def deferred_items(before: list[str]) -> list[Item]:
    if not before:
        return []
    files = sorted({f for n in before if "/" in (f := n.split("::")[0])})
    text = f"tests red before the task, still red: {', '.join(before)}"
    return [Item("bugfix", text, files, "red before the task")]


def left(events: list[dict[str, Any]]) -> list[str]:
    """The newly red and the not attributed tests of the final checks the final gate was
    last approved with."""
    red: list[str] = []
    last: dict[str, Any] = {}
    for e in events:
        if e.get("kind") == "final_gates":
            last = e
        elif e.get("kind") == "human_gate" and e.get("gate") == "final" and e.get("approved"):
            red = [str(x) for k in ("newly_red", "red_unknown") for x in last.get(k) or []]
    return red
