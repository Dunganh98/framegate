"""An existing test that is red at the final gate: no default when the task turned it red, a
follow-up when it was red before (newly_red.py)."""

from __future__ import annotations

import json
import pathlib
from typing import Any

from conftest import git, init_git
from framegate import defaults, gates, newly_red
from framegate.adapters import base, python_start
from framegate.adapters.base import TestCase, TestRun
from framegate.orchestrator import NOTHING_BUILT_ASK, Orchestrator
from framegate.replay import score
from framegate.state import set_marker
from test_checks import adapter_for, write
from test_replay import event, scored

NEW = "tests.test_old.TestRange::test_stale"
OLD = "tests/test_debt.py::test_todo"


def test_the_final_regression_records_new_and_old_red_tests(
    tmp_path: pathlib.Path, monkeypatch: Any
) -> None:
    write(tmp_path, "specs/f/requirements.md", "Mode: bugfix\n")
    write(tmp_path, f"out/f/{gates.BASELINE_FILE}", json.dumps({"failing": [OLD]}))
    adapter = adapter_for(tmp_path)
    cases = [TestCase(NEW, "failed"), TestCase(OLD, "failed"), TestCase("t::ok", "passed")]
    run = TestRun("failed", 1, "1 failed", cases)
    monkeypatch.setattr(gates.suite_run, "whole_suite", lambda a: run)
    res = gates.regression_expecting(adapter, gates.ExpectedRed(), {OLD}, "f")
    assert res.status == "FAIL" and NEW in res.output
    assert newly_red.read(adapter.cfg, "f") == ([NEW], [OLD])
    newly_red.clear(adapter.cfg, "f")
    assert newly_red.read(adapter.cfg, "f") == ([], [])


def test_a_newly_red_test_is_a_gate_item_without_a_default() -> None:
    orch = Orchestrator.__new__(Orchestrator)
    parked = {"label": newly_red.REPAIR_LABEL, "reason": "question"}
    prog = {"completed_steps": [1], "newly_red": [NEW], "parked": [parked]}
    ask = orch.parked_ask(prog, parked)
    assert NEW in ask and defaults.no_default(ask) and defaults.options(ask) == ["A", "B"]
    assert defaults.unclear(ask, "ok") and defaults.takes_default(ask, "A")
    assert not defaults.takes_default(ask, "B: approved")
    assert orch.parked_ask(prog, {"label": "step 2"}) == ""
    assert orch.parked_ask({**prog, "newly_red": []}, parked) == ""
    assert orch.parked_ask({"newly_red": [NEW]}, parked) == NOTHING_BUILT_ASK
    q = newly_red.question([NEW])
    assert newly_red.is_question(f"[final gates] {q}") and defaults.unclear(q, "ok")
    assert defaults.takes_default(q, "A") and not newly_red.is_question("[x] another")


def test_a_test_red_before_the_task_is_a_follow_up_not_a_gate_item() -> None:
    assert newly_red.section([]) == [] and newly_red.deferred_items([]) == []
    lines = newly_red.section([OLD])
    assert lines[0] == "## Tests red before the task: 1" and f"- {OLD}" in lines
    (item,) = newly_red.deferred_items([OLD])
    assert (item.kind, item.files) == ("bugfix", ["tests/test_debt.py"]) and OLD in item.text


def test_the_scorecard_names_a_test_left_red() -> None:
    events = [
        event("final_gates", passed=False, failed=["regression"], newly_red=[NEW]),
        event("human_gate", gate="final", approved=True),
    ]
    assert newly_red.left(events) == [NEW] and newly_red.left(events[:1]) == []
    green = [event("final_gates", passed=True), event("human_gate", gate="final", approved=True)]
    assert newly_red.left([*events, *green]) == []
    cells = score._cells(scored("a", red_left=[NEW]))
    assert cells[2] == "good, existing test red"
    assert cells[-1] == f"existing test(s) left red: {NEW}"
    assert score._cells(scored("a", red_left=[]))[2] == "good"
    assert score._cells(scored("a", verdict="bad", red_left=[NEW]))[2] == "bad"


OLD_TESTS = """\
from calc import add


def test_sum() -> None:
    assert add(1, 2) == 3


def test_debt() -> None:
    assert add(1, 2) == 4


def test_bug() -> None:
    assert add(0, 0) == 1
"""
TAGGED = "import pytest\n" + OLD_TESTS.replace(
    "def test_bug", '@pytest.mark.req("FT-R-001")\ndef test_bug'
)
NEW_TEST = "\n\ndef test_added() -> None:\n    assert add(2, 2) == 5\n"
SUM, DEBT, BUG, ADDED = (f"tests.test_old::test_{n}" for n in ("sum", "debt", "bug", "added"))
LOADS = "tests.test_load::test_loads"


def task_repo(root: pathlib.Path) -> Any:
    init_git(root)
    write(root, ".gitignore", "out/\n")
    write(root, "calc.py", "def add(a: int, b: int) -> int:\n    return a + b\n")
    write(root, "tests/__init__.py", "")
    write(root, "tests/test_old.py", OLD_TESTS)
    write(root, "tests/test_load.py", "import nope\n\n\ndef test_loads() -> None:\n    assert 1\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    write(root, "specs/f/requirements.md", "FT-R-001\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "f: spec approved")
    adapter = adapter_for(root)
    set_marker(adapter.cfg, "spec-approved/f")
    return adapter


def attribution_events(root: pathlib.Path) -> list[dict[str, Any]]:
    lines = (root / "out/events.jsonl").read_text(encoding="utf-8").splitlines()
    return [e for e in map(json.loads, lines) if e["kind"] == "red_attribution"]


def test_red_tests_run_once_more_on_the_start_commit(tmp_path: pathlib.Path) -> None:
    adapter = task_repo(tmp_path)
    write(tmp_path, "calc.py", "def add(a: int, b: int) -> int:\n    return a - b\n")
    write(tmp_path, "tests/test_old.py", TAGGED + NEW_TEST)
    write(tmp_path, "tests/test_load.py", "def test_loads() -> None:\n    assert 0\n")
    res = gates.regression_recording(adapter, "f").run()
    assert res.status == "FAIL" and res.summary == f"{newly_red.LEFT_OUT}: 1"
    assert newly_red.read(adapter.cfg, "f") == ([SUM], [DEBT])
    assert newly_red.unknown(adapter.cfg, "f") == [f"{LOADS} (its file does not load there)"]
    (found,) = attribution_events(tmp_path)
    assert found["outcomes"][SUM] == "newly red" and found["outcomes"][DEBT] == "red before"
    assert found["outcomes"][ADDED] == "not a test at the start" and BUG not in found["outcomes"]
    assert len(git(tmp_path, "worktree", "list").splitlines()) == 1

    git(tmp_path, "checkout", "-q", "--", "calc.py", "tests")
    write(tmp_path, "tests/test_load.py", "def test_loads() -> None:\n    assert 1\n")
    res = gates.regression_recording(adapter, "f").run()
    assert res.status == "PASS" and res.summary == f"{newly_red.LEFT_OUT}: 2"
    assert newly_red.read(adapter.cfg, "f") == ([], [BUG, DEBT])
    assert newly_red.unknown(adapter.cfg, "f") == []


class Old:
    def __init__(self, adapter: Any, monkeypatch: Any, found: dict[str, str] | None) -> None:
        self.asked: list[list[str]] = []
        self.found = found
        self.trees: list[pathlib.Path] = []
        monkeypatch.setattr(python_start, "outcomes_at", self.run)

    def run(
        self, adapter: Any, tree: pathlib.Path, names: list[str], timeout: float
    ) -> dict[str, str] | None:
        assert (tree / "calc.py").is_file() and timeout == 3600
        self.trees.append(tree)
        self.asked.append(list(names))
        return self.found


def test_only_red_tests_without_an_answer_are_run(tmp_path: pathlib.Path, monkeypatch: Any) -> None:
    adapter = task_repo(tmp_path)
    old = Old(adapter, monkeypatch, {SUM: "passed", DEBT: "failed", LOADS: "timed out after 9 s"})
    green = TestRun("passed", 0, "", [TestCase(SUM, "passed")])
    assert newly_red.sorted_out(adapter, "f", green, []) == (green, [])
    assert old.asked == [] and not (tmp_path / "out/events.jsonl").exists()

    red = TestRun("failed", 1, "", [TestCase(n, "failed") for n in (SUM, DEBT, LOADS)])
    run, left_out = newly_red.sorted_out(adapter, "f", red, [SUM, DEBT, LOADS])
    assert left_out == [DEBT] and run.status == "failed" and old.asked == [[LOADS, DEBT, SUM]]
    assert newly_red.unknown(adapter.cfg, "f") == [f"{LOADS} (timed out after 9 s)"]
    assert not old.trees[0].exists()
    newly_red.sorted_out(adapter, "f", red, [SUM, DEBT, LOADS])
    assert old.asked[1:] == [[LOADS]]

    only_old = TestRun("failed", 1, "", [TestCase(DEBT, "failed")])
    assert newly_red.sorted_out(adapter, "f", only_old, [DEBT])[0].status == "passed"
    assert len(old.asked) == 2

    write(tmp_path, "specs/f/requirements.md", "Mode: bugfix\n")
    write(tmp_path, f"out/f/{gates.BASELINE_FILE}", json.dumps({"failing": [DEBT]}))
    assert newly_red.sorted_out(adapter, "f", red, [SUM, DEBT], {DEBT}) == (red, [])
    assert newly_red.read(adapter.cfg, "f") == ([SUM], [DEBT]) and len(old.asked) == 2


def test_a_failed_run_on_the_start_commit_removes_its_worktree(
    tmp_path: pathlib.Path, monkeypatch: Any
) -> None:
    adapter = task_repo(tmp_path)
    trees: list[pathlib.Path] = []

    def boom(adapter: Any, tree: pathlib.Path, names: list[str], timeout: float) -> Any:
        trees.append(tree)
        raise OSError("no interpreter")

    monkeypatch.setattr(python_start, "outcomes_at", boom)
    red = TestRun("failed", 1, "", [TestCase(SUM, "failed")])
    assert newly_red.sorted_out(adapter, "f", red, [SUM]) == (red, [])
    assert newly_red.unknown(adapter.cfg, "f") == [
        f"{SUM} (no run on the start commit: no interpreter)"
    ]
    assert not trees[0].exists()
    assert len(git(tmp_path, "worktree", "list").splitlines()) == 1


def test_a_timeout_on_the_start_commit_leaves_the_test_not_attributed(
    tmp_path: pathlib.Path, monkeypatch: Any
) -> None:
    adapter = task_repo(tmp_path)
    cut = (base.TIMEOUT_CODE, "TIMEOUT")
    monkeypatch.setattr(base, "run_command", lambda cmd, cwd, **kw: cut)
    found = python_start.outcomes_at(adapter, tmp_path, [SUM, "tests.test_gone::test_x"], 5)
    assert found == {SUM: "timed out after 5 s", "tests.test_gone::test_x": "absent"}
    assert python_start.outcomes_at(object(), tmp_path, [SUM], 5) is None


def test_an_adapter_that_cannot_run_the_start_commit_records_nothing(
    tmp_path: pathlib.Path, monkeypatch: Any
) -> None:
    adapter = task_repo(tmp_path)
    Old(adapter, monkeypatch, None)
    red = TestRun("failed", 1, "", [TestCase(SUM, "failed")])
    assert newly_red.sorted_out(adapter, "f", red, [SUM]) == (red, [])
    assert newly_red.read(adapter.cfg, "f") == ([], [])
    assert newly_red.unknown(adapter.cfg, "f") == []


def test_a_test_that_is_not_attributed_is_a_gate_item_without_a_default() -> None:
    unsure = [f"{LOADS} (timed out after 9 s)"]
    q = newly_red.question([], unsure)
    assert newly_red.is_question(q) and unsure[0] in q and defaults.no_default(q)
    assert newly_red.HEAD not in q and newly_red.HEAD in newly_red.question([NEW], unsure)
    orch = Orchestrator.__new__(Orchestrator)
    parked = {"label": newly_red.REPAIR_LABEL, "reason": "question"}
    ask = orch.parked_ask({"completed_steps": [1], "red_unknown": unsure}, parked)
    assert unsure[0] in ask and defaults.no_default(ask)
    events = [
        event("final_gates", passed=False, newly_red=[NEW], red_unknown=unsure),
        event("human_gate", gate="final", approved=True),
    ]
    assert newly_red.left(events) == [NEW, *unsure]
