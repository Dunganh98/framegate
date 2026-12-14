"""Assertions of the feature's tests that never ran (final gate, after the coverage run).

Seen live (a C# feature): a test asserted `Refund > 0` only `if` the order was cancelled;
the pinned data has no cancelled order, so the line never ran and the test passed. The
test-smell scan sees loops over picked cases, not an `if`; the test writer raised it as a
question, and nothing mechanical stopped it.

The coverage run of the final gates records the lines of the test files the feature added or
changed (LanguageAdapter.coverage_checks, `cover_tests`). A test that ran, with an assertion
line that has no hit, fails this check. Left out:
- tests that did not run at all in this run (another check's business),
- tests that were there before the feature (as in test_smells),
- assertions that always fail (`pytest.fail`, `Assert.Fail`, `assert False`): guards,
- a line marked `unreached: <why>` in a comment on it or on the line above (the human's
  answer that the case needs no data).

In the TESTS phase (before_code) the runs of the check before it (checks/baseline.py) record
the test files' lines too, so the same tests do not run twice on the same tree.
"""

from __future__ import annotations

import json
import pathlib
import re

from framegate import suite_run
from framegate.adapters.base import (
    CheckResult,
    LanguageAdapter,
    TestCase,
    cobertura_hits,
    parse_junit,
)
from framegate.checks import test_smells
from framegate.config import Config
from framegate.report import short_name
from framegate.specs import feature_ids

NAME = "unreached assertions (feature tests)"
#: `# unreached: <why>` / `// unreached: <why>` on the assertion's line or the line above
MARKED = re.compile(r"(?:#|//)\s*unreached:\s*\S", re.I)


def feature_test_files(adapter: LanguageAdapter, feature: str) -> list[str]:
    """The test files the feature added or changed (since spec-approved/<feature>), without
    the review tests: the reviewer writes them against the finished code."""
    cfg = adapter.cfg
    files = test_smells.feature_files(adapter, feature)
    if not files:
        return []
    tests = cfg.paths.tests.rstrip("/") + "/"
    review = cfg.paths.review_tests.rstrip("/") + "/"
    suffixes = tuple(adapter.source_suffixes)
    return sorted(
        f
        for f in files
        if f.startswith(tests)
        and not f.startswith(review)
        and (not suffixes or f.endswith(suffixes))
        and (cfg.root / f).is_file()
    )


def find(
    adapter: LanguageAdapter,
    feature: str,
    files: list[str],
    hits: dict[str, dict[int, int]],
    only: set[str] | None = None,
) -> list[str]:
    """`<file>:<line>: <test>: <the line>` for every assertion that never ran. `only`: the
    tests that count (by function name; None = all)."""
    added = test_smells.added_text(adapter, feature, set(files))
    found = []
    for rel in files:
        lines = hits.get(rel)
        if not lines:
            continue
        text = (adapter.cfg.root / rel).read_text(encoding="utf-8-sig", errors="replace")
        source = text.splitlines()
        for test in adapter.test_assertions(rel):
            if test_smells.is_old_test(f"{rel}::{test.name}", added):
                continue
            if only is not None and test.name not in only:
                continue
            if not any(lines.get(n, 0) > 0 for n in range(test.first, test.last + 1)):
                continue  # the test did not run here
            for n in test.lines:
                if lines.get(n) != 0:
                    continue  # it ran, or the line is not one the coverage tool records
                here = source[n - 1] if 0 < n <= len(source) else ""
                above = source[n - 2] if 1 < n <= len(source) + 1 else ""
                if MARKED.search(here) or MARKED.search(above):
                    continue
                found.append(f"{rel}:{n}: {test.name}: {here.strip()[:120]}")
    return found


#: out/<feature>/<this>: the tree the baseline runs saw and their reports
RUNS = "line_runs.json"


def share_runs(cfg: Config, feature: str) -> None:
    """Before the baseline runs: note the tree, so that they record the test lines."""
    path = cfg.feature_out(feature) / RUNS
    path.unlink(missing_ok=True)
    if cfg.unreached_assertions and (tree := suite_run.tree_key(cfg)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"tree": tree, "runs": []}), encoding="utf-8")


def _runs(cfg: Config, feature: str) -> dict[str, list[str]] | None:
    try:
        data = json.loads((cfg.feature_out(feature) / RUNS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("runs"), list) else None


def lines_report(cfg: Config, feature: str, report: str) -> pathlib.Path | None:
    """Where a baseline run with the JUnit report `report` records the test lines (None:
    nobody asked, share_runs)."""
    data = _runs(cfg, feature)
    if data is None:
        return None
    out = cfg.feature_out(feature)
    data["runs"].append(report)
    (out / RUNS).write_text(json.dumps(data), encoding="utf-8")
    return out / f"{report}.lines.xml"


def shared_runs(
    cfg: Config, feature: str
) -> tuple[dict[str, dict[int, int]], list[TestCase]] | None:
    """The line hits and the cases of the baseline runs; None unless they ran on the tree as
    it is now and each left both reports."""
    data = _runs(cfg, feature)
    if not data or not data["runs"] or data.get("tree") != suite_run.tree_key(cfg):
        return None
    out = cfg.feature_out(feature)
    junits = [out / r for r in data["runs"]]
    xmls = [out / f"{r}.lines.xml" for r in data["runs"]]
    if not all(p.is_file() for p in [*junits, *xmls]):
        return None
    try:
        return cobertura_hits(xmls, cfg.root), [c for j in junits for c in parse_junit(j)]
    except Exception:  # a cut-off report: run again
        return None


def before_code(adapter: LanguageAdapter, feature: str) -> CheckResult:
    """The same in the TESTS phase, for the tests that pass before the code (a refactor's
    characterization tests, a bug fix's must-not-change tests): one run of the feature's
    tests that records the test files only. A red test stops at its first failing line, so
    it says nothing here; a feature's tests are judged at the final gate."""
    cfg = adapter.cfg
    files = feature_test_files(adapter, feature)
    if not files:
        return CheckResult("PASS", "No test file added or changed by this feature.")
    junit = cfg.feature_out(feature) / "unreached_tests.xml"
    hits, cases, note = (
        (*shared, "")
        if (shared := shared_runs(cfg, feature))
        else (adapter.test_line_run(sorted(feature_ids(cfg, feature)), junit))
    )
    if not hits or cases is None:
        return CheckResult("SKIPPED", f"SKIPPED: {note or 'the run recorded no test file'}")
    red = {short_name(c.name).split("[")[0] for c in cases if c.outcome != "passed"}
    green = {short_name(c.name).split("[")[0] for c in cases} - red
    return _verdict(find(adapter, feature, files, hits, green))


def check(adapter: LanguageAdapter, feature: str) -> CheckResult:
    files = feature_test_files(adapter, feature)
    if not files:
        return CheckResult("PASS", "No test file added or changed by this feature.")
    hits, note = adapter.test_line_hits()
    if not hits:
        return CheckResult("SKIPPED", f"SKIPPED: {note}")
    return _verdict(find(adapter, feature, files, hits))


def _verdict(found: list[str]) -> CheckResult:
    if not found:
        return CheckResult("PASS", "Every assertion of the feature's tests ran.")
    return CheckResult(
        "FAIL",
        "ASSERTIONS THAT NEVER RAN (the test passed without them; the data holds no such "
        "case):\n"
        + "\n".join(f"  {x}" for x in found)
        + "\nUse data that holds the case (the spec's fixture table), or build the case in "
        "the test. A check that may stay unreached by the human's decision: mark its line "
        "`unreached: <why>` in a comment.",
        f"{len(found)} assertion(s) never ran",
    )
