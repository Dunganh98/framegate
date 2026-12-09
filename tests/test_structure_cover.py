from __future__ import annotations

import pathlib

import pytest

from conftest import DemoRepo, git
from framegate import gates, pycheck, report
from framegate.adapters import get_adapter
from framegate.adapters.base import Check, CheckResult, TestScope
from framegate.adapters.python import PythonAdapter
from framegate.checks import structure_cover
from framegate.config import load_config
from framegate.state import log_event

SRC = "src/demo/__init__.py"
TIDY = "\n\ndef tidy() -> int:\n    return 1\n"
NEW_TEST = (
    'import pytest\n\n\n@pytest.mark.req("DEMO-R-001")\ndef test_new() -> None:\n    assert True\n'
)
OLD_TEST = "from demo import tidy\n\n\ndef test_old() -> None:\n    assert tidy() == 1\n"


def tidied(r: DemoRepo) -> int:
    git(r.root, "add", "-A")
    git(r.root, "commit", "-qm", "task")
    path = r.root / SRC
    path.write_text(path.read_text(encoding="utf-8") + TIDY, "utf-8")
    git(r.root, "add", "-A")
    git(r.root, "commit", "-qm", "demo: structure fixes")
    return len(path.read_text(encoding="utf-8").splitlines())


def test_the_existing_tests_add_to_the_coverage_of_a_structure_fix(demo_repo: DemoRepo) -> None:
    r = demo_repo
    (r.root / "tests" / "test_old.py").write_text(OLD_TEST, "utf-8")
    (r.root / "tests" / "test_new.py").write_text(NEW_TEST, "utf-8")
    tidied(r)
    adapter = get_adapter(load_config(r.root))
    mine = TestScope(["DEMO-R-001"])
    assert [c.run().status for c in adapter.coverage_checks("HEAD~1", mine)][-1] == "FAIL"
    more = TestScope(["DEMO-R-001"], also=["tests/test_old.py"])
    assert [c.run().status for c in adapter.coverage_checks("HEAD~1", more)][-1] == "PASS"
    out = TestScope(["DEMO-R-001"], also=["tests/test_old.py"], skip=["tests.test_old::test_old"])
    assert [c.run().status for c in adapter.coverage_checks("HEAD~1", out)][-1] == "FAIL"


def test_a_test_name_of_a_report_as_pytest_names_it(tmp_path: pathlib.Path) -> None:
    (tmp_path / "tests" / "unit").mkdir(parents=True)
    (tmp_path / "tests" / "unit" / "test_a.py").write_text("", "utf-8")
    assert pycheck.node_id(tmp_path, "tests.unit.test_a::test_x[1]") == (
        "tests/unit/test_a.py::test_x[1]"
    )
    assert pycheck.node_id(tmp_path, "tests.unit.test_a.TestC::test_y") == (
        "tests/unit/test_a.py::TestC::test_y"
    )
    assert pycheck.node_id(tmp_path, "tests.gone::test_z") == ""
    args = pycheck.also_args(tmp_path, ["tests/t.py"], ["tests.unit.test_a::test_x", "no::t"])
    assert args == ["tests/t.py", "--deselect", "tests/unit/test_a.py::test_x", "--cov-append"]


def test_the_final_gate_reuses_the_fix_gate_or_measures_again(
    demo_repo: DemoRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = demo_repo
    last = tidied(r)
    adapter = get_adapter(load_config(r.root))
    cfg = adapter.cfg
    fail = CheckResult("FAIL", f"{SRC} (50.0%): Missing lines {last}")
    asked: list[TestScope | None] = []

    def fake(
        self: object, base: str, scope: TestScope | None = None, tests: object = ()
    ) -> list[Check]:
        asked.append(scope)
        again = scope is not None and bool(scope.also)
        res = CheckResult("PASS", "all reached") if again else fail
        return [
            Check("coverage run", lambda: CheckResult("PASS")),
            Check("diff coverage", lambda: res),
        ]

    monkeypatch.setattr(PythonAdapter, "coverage_checks", fake)
    old: list[str] = []
    monkeypatch.setattr(gates, "existing_test_files", lambda a, f: (old, [], []))
    cov = TestScope(["DEMO-R-001"])
    assert structure_cover.only_structure(cfg, "demo", fail.output) == 1  # by the commit's name
    sha = git(r.root, "rev-parse", "HEAD").strip()
    log_event(cfg, "demo", "structure_fixed", findings=["x"], commits=[sha])
    res = structure_cover.final(adapter, "demo", "HEAD~1", cov, [])[-1].run()
    assert res.status == "PASS" and structure_cover.REUSED in res.summary and len(asked) == 1

    (r.root / "note.txt").write_text("a later commit\n", "utf-8")
    git(r.root, "add", "-A")
    git(r.root, "commit", "-qm", "demo: final repair")
    assert structure_cover.final(adapter, "demo", "HEAD~2", cov, [])[-1].run() is fail
    old.append("tests/test_old.py")  # an existing test of the changed code
    res = structure_cover.final(adapter, "demo", "HEAD~2", cov, [])[-1].run()
    assert res.status == "PASS" and res.output.startswith(structure_cover.AGAIN)
    assert asked[-1] is not None and asked[-1].req_ids == ["DEMO-R-001"]
    assert asked[-1].also == ["tests/test_old.py"]

    mixed = CheckResult("FAIL", f"{SRC} (50.0%): Missing lines 1,{last}")
    monkeypatch.setattr(
        PythonAdapter,
        "coverage_checks",
        lambda self, base, scope=None, tests=(): [Check("diff coverage", lambda: mixed)],
    )
    assert structure_cover.final(adapter, "demo", "HEAD~2", cov, [])[-1].run() is mixed


def test_a_structure_finding_the_implementer_undid_is_a_note_and_a_follow_up() -> None:
    events = [
        {
            "kind": "gate",
            "step": "structure fixes",
            "passed": False,
            "failed": ["old"],
            "attempt": 1,
        },
        {"kind": "structure_findings"},
        {"kind": "gate", "step": "step 1", "passed": False, "failed": ["lint"], "attempt": 1},
        {
            "kind": "gate",
            "step": "structure fixes",
            "passed": False,
            "failed": ["cov"],
            "attempt": 1,
        },
        {"kind": "gate", "step": "structure fixes", "passed": True, "attempt": 2},
    ]
    why = structure_cover.dropped(events)
    assert why == ["cov (attempt 1)"]
    later = structure_cover.later(["split parse()"], why)
    assert later[0]["kind"] == "refactor" and "split parse()" in later[0]["text"]
    assert "cov (attempt 1)" in later[0]["text"]
    done = [{"kind": "structure_not_applied", "findings": ["split parse()"], "failed": why}]
    facts = report.final_facts("demo", [], {}, done, [], "", "")
    assert "## Structure findings not applied" in facts and "- split parse()" in facts
    assert "undid the change after: cov (attempt 1)" in facts
