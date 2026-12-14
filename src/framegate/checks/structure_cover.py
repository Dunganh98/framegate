from __future__ import annotations

import dataclasses
import functools
from collections.abc import Sequence
from typing import Any

from framegate.adapters.base import (
    GATE_NAMES,
    Check,
    CheckResult,
    LanguageAdapter,
    TestScope,
    uncovered_lines,
)
from framegate.checks import passed_code
from framegate.config import Config
from framegate.state import GitError, git, read_events

LABEL = "structure fixes"
REVIEW_LABEL = "review fixes"
LINT_ONLY = "its gate fails on the lint check alone: the fix is not applied (its diff is kept)"
REUSED = "structure-fix line(s) left out: their own gate reached them and the code is as it was"
AGAIN = "Measured again with the existing tests of the changed code (structure-fix lines only):"


def commits(cfg: Config, feature: str) -> set[str]:
    found = {
        str(c)
        for e in read_events(cfg, feature)
        if e.get("kind") == "structure_fixed"
        for c in e.get("commits") or []
    }
    try:
        log = git(cfg, "log", "--format=%H", "--fixed-strings", f"--grep={feature}: {LABEL}")
    except GitError:
        log = ""
    return found | set(log.split())


def only_structure(cfg: Config, feature: str, output: str) -> int:
    mine = commits(cfg, feature)
    missing = uncovered_lines(output)
    if not mine or not missing:
        return 0
    for rel, lines in missing.items():
        for n in sorted(lines):
            try:
                blame = git(cfg, "blame", "--porcelain", "-L", f"{n},{n}", "--", rel)
            except GitError:
                return 0
            if blame.split(" ", 1)[0] not in mine:
                return 0
    return sum(len(v) for v in missing.values())


def scope(adapter: LanguageAdapter, feature: str, base: TestScope | None) -> TestScope | None:
    from framegate import gates

    if base is None:
        return None
    try:
        files = gates.existing_test_files(adapter, feature)[0]
    except Exception:
        files = []
    known = sorted(gates.regression_baseline(adapter.cfg, feature))
    return dataclasses.replace(base, also=files, skip=known)


def fix(adapter: LanguageAdapter, feature: str, cover_base: str) -> list[Check]:
    from framegate import gates

    cov = scope(adapter, feature, gates.final_scopes(adapter, feature)[0])
    found = adapter.coverage_checks(cover_base, cov)
    return [
        dataclasses.replace(passed_code.no_code(adapter, cover_base, k), slow=True) for k in found
    ]


def green_here(cfg: Config, feature: str) -> bool:
    done = [e for e in read_events(cfg, feature) if e.get("kind") == "structure_fixed"]
    try:
        head = git(cfg, "rev-parse", "HEAD").strip()
    except GitError:
        return False
    return bool(done) and head in (done[-1].get("commits") or [])[:1]


def final(
    adapter: LanguageAdapter,
    feature: str,
    tag: str,
    cov: TestScope | None,
    cover_tests: Sequence[str],
) -> list[Check]:
    from framegate import task_base

    base_ref = task_base.task_base(adapter, tag) or tag
    found = adapter.coverage_checks(base_ref, cov, cover_tests)
    found = [dataclasses.replace(k, slow=True) for k in found]
    if cov is None or not feature:
        return found

    def run(check: Check) -> CheckResult:
        res = check.run()
        lines = only_structure(adapter.cfg, feature, res.output) if res.status == "FAIL" else 0
        if not lines:
            return res
        if green_here(adapter.cfg, feature):
            note = f"{lines} {REUSED}"
            return CheckResult("PASS", f"{res.output}\n{note}", summary=note)
        more = scope(adapter, feature, cov)
        if more is None or not more.also:
            return res
        again = [k.run() for k in adapter.coverage_checks(base_ref, more, cover_tests)]
        last = again[-1]
        return dataclasses.replace(last, output=f"{AGAIN}\n{last.output}")

    return [
        Check(k.name, functools.partial(run, k), k.needs_green, slow=True)
        if k.name.startswith("diff coverage")
        else k
        for k in found
    ]


def lint_only(item: dict[str, Any], failed: list[str]) -> str:
    """LINT_ONLY for a review or structure fix whose gate fails on lint alone, "" else: it
    parks at once. Seen live: 7 such gates, each paid with another attempt."""
    mine = item.get("label") in (LABEL, REVIEW_LABEL)
    return LINT_ONLY if mine and failed == [GATE_NAMES["lint"]] else ""


def dropped(events: list[dict[str, Any]]) -> list[str]:
    failed: list[str] = []
    for e in events:
        if e.get("kind") == "structure_findings":
            failed = []
        elif e.get("kind") == "gate" and e.get("step") == LABEL and not e.get("passed"):
            names = ", ".join(e.get("failed") or []) or "its gate"
            failed.append(f"{names} (attempt {e.get('attempt')})")
    return failed


def later(findings: list[str], failed: list[str]) -> list[dict[str, Any]]:
    why = f" (it failed: {'; '.join(failed)})" if failed else ""
    how = "the implementer undid it; noted in the final summary"
    text = "structure finding, not applied"
    return [
        {"kind": "refactor", "text": f"{text}{why}: {x}", "files": [], "how": how} for x in findings
    ]
