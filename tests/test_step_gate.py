"""The step gate's own checks: plan `Reword:` lines, and the notes of a gate whose tests pass."""

from __future__ import annotations

import pathlib

import pytest

from conftest import git, init_git
from framegate import gates, report, state
from framegate.adapters.base import Check, CheckResult
from framegate.checks import passed_code, plan_rewords, step_notes, steps_log
from framegate.gates import gate_report
from test_checks import adapter_for, write

PLAN = """\
## Step 1: add
Covers: FT-R-001
Reword: `src/pkg/a.py`:1-3 and 12
Reword: src/pkg/b.py:2, docs/none.md:4-5

## Step 2: neg
Covers: FT-R-002
Reword: src/pkg/a.py:9-10
"""
REQUIREMENTS = """\
FT-R-001 FT-R-002

## Existing data this spec reads
| Words in the spec | Exact member / event | Set where | Assigned as |
|---|---|---|---|
| the limit | `Limits.max_size` | a.py: add | `n/a` |
"""
A = '''\
"""Adds.

Old text."""

MAX = 3


def add(a: int, b: int) -> int:
    # max_size caps the sum
    if a > 100:
        return 0
    return a + b  # plain


def neg(a: int) -> int:
    raise NotImplementedError
'''
B = "X = 1\n# old words\n"
TESTS = """\
import pytest

from pkg.a import add


@pytest.mark.req("FT-R-001")
def test_add() -> None:
    assert add(1, 2) == 3
"""
GATES = {"commands": {"lint": [], "format": [], "typecheck": []}, "mutation_tool": "none"}
NAME = plan_rewords.NAME


def repo(root: pathlib.Path) -> None:
    init_git(root)
    write(root, ".gitignore", "out/\n.phase\n.reqs\n__pycache__/\n.framegate/\n")
    write(root, "specs/f/requirements.md", REQUIREMENTS)
    write(root, "specs/f/plan.md", PLAN)
    write(root, "src/pkg/a.py", A)
    write(root, "src/pkg/b.py", B)
    write(root, "tests/test_f.py", TESTS)
    write(root, "pyproject.toml", "[tool.pytest.ini_options]\npythonpath = ['src']\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "spec")


def test_the_ranges_of_a_reword_line() -> None:
    assert plan_rewords.step_ranges(PLAN, [1, 2, 3]) == {
        1: [("src/pkg/a.py", 1, 3), ("src/pkg/a.py", 12, 12), ("src/pkg/b.py", 2, 2),
            ("docs/none.md", 4, 5)],
        2: [("src/pkg/a.py", 9, 10)],
    }  # fmt: skip
    assert plan_rewords.ranges("Reword the text in a.py:3\n") == []
    assert plan_rewords.touched("@@ -2 +2 @@\n", 1, 3)
    assert plan_rewords.touched("@@ -3,0 +4,2 @@\n", 3, 5)
    assert not plan_rewords.touched("@@ -3,0 +4,2 @@\n@@ -9,2 +11 @@\n", 4, 8)


def test_a_reword_after_other_text_is_refused_at_the_spec_check() -> None:
    assert plan_rewords.spec_problems(PLAN) == []
    late = PLAN + "Change the cap. Reword: src/pkg/a.py:9-10\nReword the text in a.py:3\n"
    found = plan_rewords.spec_problems(late + "<!-- note. Reword: src/pkg/a.py:1 -->\n")
    assert len(found) == 1 and found[0].startswith("plan.md step 2: `Reword:` is not at the")


def test_a_reword_the_step_did_not_do_fails_its_gate(tmp_path: pathlib.Path) -> None:
    repo(tmp_path)
    a = adapter_for(tmp_path, {"gates": GATES, "protected": {"paths": []}})
    state.set_marker(a.cfg, "spec-approved/f")
    state.set_reqs(a.cfg, ["FT-R-001"])
    assert NAME not in gate_report(a, "f", "step").results  # no step named: not checked

    res = plan_rewords.check(a, "f", [1])
    assert res.status == "FAIL" and res.summary == "0/3 range(s) touched"
    assert "REWORD NOT DONE: src/pkg/b.py:2-2 (plan step 1): the file is not changed" in res.output
    assert "not checked (no such file when the spec was approved): docs/none.md:4-5" in res.output

    # two lines added above shift the file: the old line numbers still count
    text = A.replace("Old text.", "New text.").replace("MAX = 3\n", "MAX = 3\nMIN = 0\nMID = 1\n")
    write(tmp_path, "src/pkg/a.py", text.replace("# plain", "# the sum"))
    write(tmp_path, "src/pkg/b.py", "X = 1\n# new words\n")
    assert plan_rewords.check(a, "f", [1]).status == "PASS"
    batch = plan_rewords.check(a, "f", [1, 2])
    assert batch.status == "FAIL" and batch.summary == "3/4 range(s) touched"
    assert "REWORD NOT DONE: src/pkg/a.py:9-10 (plan step 2): the lines are" in batch.output
    rep = gate_report(a, "f", "step", steps=[1, 2])
    assert NAME in rep.failed and "src/pkg/a.py:9-10" in rep.outputs[NAME]
    assert NAME not in gate_report(a, "f", "step", steps=[1]).failed


def test_a_green_step_gate_notes_unexecuted_lines_and_stale_comments(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo(tmp_path)
    a = adapter_for(tmp_path, {"gates": GATES, "protected": {"paths": []}})
    state.set_reqs(a.cfg, ["FT-R-001"])
    assert step_notes.lines(a, "f") == []  # nothing changed
    write(tmp_path, "src/pkg/a.py", A.replace("return a + b  # plain", "return b + a  # plain"))

    assert step_notes.members(a.cfg, "f") == ["max_size"]
    assert step_notes.stale_candidates(a, "f", ["src/pkg/a.py"]) == [
        "src/pkg/a.py:9: # max_size caps the sum"
    ]
    notes = gate_report(a, "f", "step", steps=[1]).notes
    assert notes[-2:] == [step_notes.STALE, "  src/pkg/a.py:9: # max_size caps the sum"]
    if len(notes) > 2:  # with pytest-cov in the environment
        assert notes[:2] == [step_notes.UNEXECUTED, "  src/pkg/a.py add: 11"]

    hits = {"src/pkg/a.py": {10: 1, 11: 0, 12: 1, 16: 0}}
    monkeypatch.setattr(a, "scope_coverage_reports", lambda ids, files: (["x"], ""))
    monkeypatch.setattr(step_notes, "cobertura_hits", lambda reports, root: hits)
    assert step_notes.unexecuted(a, "f", ["src/pkg/a.py"]) == ["src/pkg/a.py add: 11"]
    monkeypatch.setattr(a, "scope_coverage_reports", lambda ids, files: ([], "no tool"))
    assert step_notes.unexecuted(a, "f", ["src/pkg/a.py"]) == []


def test_slow_checks_run_last_and_not_after_a_failed_quick_check(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo(tmp_path)
    a = adapter_for(tmp_path, {"gates": GATES, "protected": {"paths": []}})
    ran: list[str] = []

    def check(name: str, status: str, slow: bool = False, last: bool = False) -> Check:
        def run() -> CheckResult:
            ran.append(name)
            return CheckResult(status, "")

        return Check(name, run, slow=slow, last=last)

    def found(lint: str, suite: str = "PASS", whole: bool = False) -> None:
        ran.clear()
        listed = [
            *([check("whole", "PASS", last=True)] if whole else []),
            check("suite", suite, slow=True),
            check("quick", lint),
            check("cover", "PASS", True),
        ]
        monkeypatch.setattr(gates, "_checks", lambda *args: listed)

    found("FAIL")
    rep = gate_report(a, "f", "step")
    assert ran == ["quick"] and rep.failed == ["quick"] and rep.skipped == ["suite", "cover"]
    assert "SKIPPED: not run, quick failed first" in rep.report
    found("PASS", suite="FAIL")  # a failed slow check stops no other
    rep = gate_report(a, "f", "step")
    assert ran == ["quick", "suite", "cover"] and rep.failed == ["suite"] and not rep.skipped
    # the whole suite: after every other check, and only when none of them failed
    found("PASS", whole=True)
    rep = gate_report(a, "f", "final")
    assert ran == ["quick", "suite", "cover", "whole"] and rep.ok
    found("PASS", suite="FAIL", whole=True)
    rep = gate_report(a, "f", "final")
    assert ran == ["quick", "suite", "cover"] and rep.skipped == ["whole"]
    assert "SKIPPED: not run, suite failed first (a slow check runs once" in rep.report


def test_a_slow_check_is_not_run_again_on_code_it_passed_on(tmp_path: pathlib.Path) -> None:
    repo(tmp_path)
    a = adapter_for(tmp_path, {"gates": GATES, "protected": {"paths": []}})
    ran: list[str] = []

    def run(status: str = "PASS") -> CheckResult:
        ran.append(status)
        return CheckResult(status, "")

    def once(status: str = "PASS") -> CheckResult:
        return passed_code.reuse(a, "f", "old tests", "HEAD", lambda: run(status), ["t.py"])

    write(tmp_path, "src/pkg/a.py", A.replace("return a + b", "return b + a"))
    assert once("FAIL").status == "FAIL" and once().status == "PASS" and ran == ["FAIL", "PASS"]
    assert not passed_code.same_code_since(a, "HEAD")
    reworded = A.replace("return a + b", "return b + a").replace("Old text.", "New text.")
    write(tmp_path, "src/pkg/a.py", reworded.replace("# plain", "# said otherwise"))
    again = once()
    assert again.status == "PASS" and again.summary == passed_code.REUSED and len(ran) == 2
    write(
        tmp_path, "tests/test_f.py", TESTS + "\n\ndef test_more() -> None:\n    assert add(1, 1)\n"
    )
    assert once().summary == "" and len(ran) == 3
    write(tmp_path, "src/pkg/a.py", reworded.replace("a > 100", "a > 10"))
    assert once().summary == "" and len(ran) == 4

    # a fix of comments and docstrings only: its own coverage has no line to measure
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "step")
    cover = passed_code.no_code(a, "HEAD", Check("cover", run, slow=True))
    write(tmp_path, "src/pkg/b.py", B.replace("old words", "new words"))
    write(tmp_path, "src/pkg/a.py", reworded.replace("a > 100", "a > 10").replace("Adds.", "Sums."))
    assert passed_code.same_code_since(a, "HEAD")
    assert cover.slow and cover.run().status == "SKIPPED" and len(ran) == 4
    write(tmp_path, "src/pkg/b.py", "X = 2\n")
    assert cover.run().status == "PASS" and len(ran) == 5


def test_a_step_note_problem_alone_fails_no_gate(tmp_path: pathlib.Path) -> None:
    repo(tmp_path)
    git(tmp_path, "tag", "tests-approved/f")
    a = adapter_for(tmp_path, {"gates": GATES, "protected": {"paths": []}})
    state.set_reqs(a.cfg, ["FT-R-001"])
    write(tmp_path, "specs/f/plan.md", "## Step 1: add\nCovers: FT-R-001\n")
    write(tmp_path, "out/f/steps.md", "## Step 1: add\nBuilt it.\n")
    rep = gate_report(a, "f", "step", steps=[1])
    assert rep.ok and not rep.failed, rep.report
    assert f"[NOTE] {steps_log.NAME} (not blocking)" in rep.report
    assert rep.notes[-2] == steps_log.UNCORRECTED and "no decision is logged" in rep.notes[-1]
    events = state.read_events(a.cfg, "f")
    assert [e["problems"] for e in events if e["kind"] == "note_problems"] == [[rep.notes[-1]]]
    facts = report.final_facts("f", [], {}, events, [], "", "")
    assert "## Step notes that do not match the spec: 1" in facts
    # with another failure it is said to the implementer, and nothing is recorded
    write(tmp_path, "src/pkg/a.py", A.replace("return a + b  # plain", "return a - b"))
    rep = gate_report(a, "f", "step", steps=[1])
    assert rep.failed == ["tests (current + earlier steps)"] and "no decision is logged" in (
        rep.report
    )
    assert steps_log.UNCORRECTED not in rep.notes
    assert len([e for e in state.read_events(a.cfg, "f") if e["kind"] == "note_problems"]) == 1


def test_the_final_gate_takes_the_tree_checks_of_the_last_gate_on_the_same_tree(
    tmp_path: pathlib.Path,
) -> None:
    repo(tmp_path)
    git(tmp_path, "tag", "spec-approved/f")
    git(tmp_path, "tag", "tests-approved/f")
    lint = ["python", "-c", "print(1)"]
    gates_cfg = {**GATES, "commands": {**GATES["commands"], "lint": lint}}
    a = adapter_for(tmp_path, {"gates": gates_cfg, "protected": {"paths": []}})
    state.set_reqs(a.cfg, ["FT-R-001"])
    write(tmp_path, "specs/f/plan.md", "## Step 1: add\nCovers: FT-R-001\n")
    assert "unchanged since" not in gate_report(a, "f", "step", steps=[1], phase="IMPLEMENT").report
    rep = gate_report(a, "f", "final")
    said = "  unchanged since the step gate of step 1 (IMPLEMENT): not run again"
    assert f"[PASS] lint\n{said}" in rep.report and f"[PASS] frame diff\n{said}" in rep.report
    assert "[FAIL] traceability\n" in rep.report  # not passed before: it ran
    write(tmp_path, "src/pkg/b.py", B + "Y = 2\n")
    rep = gate_report(a, "f", "final")
    assert "unchanged since" not in rep.report and "[PASS] lint" in rep.report
    assert rep.report.count("unchanged since the final gate") == 0
    again = gate_report(a, "f", "final").report
    assert again.count("unchanged since the final gate: not run again") == 3  # and test smells
