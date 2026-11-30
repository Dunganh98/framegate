from __future__ import annotations

import time
from typing import Any

from conftest import DemoRepo
from framegate import red_ids, retro, stats
from framegate.adapters import get_adapter
from framegate.config import load_config

JUNIT = """\
<testsuite>
<testcase classname="tests.test_demo" name="test_add"><failure message="boom"/></testcase>
<testcase classname="tests.test_demo" name="test_types"><error message="boom"/></testcase>
<testcase classname="tests.test_demo" name="test_ok"/>
<testcase classname="tests.test_old" name="test_other"><failure message="boom"/></testcase>
</testsuite>
"""
TESTS = """\
import pytest


@pytest.mark.req("DEMO-R-001")
def test_add():
    assert False


@pytest.mark.req("DEMO-R-001", "DEMO-E-001")
def test_types():
    assert False
"""


def test_red_tests_of_a_gate_per_spec_id(demo_repo: DemoRepo) -> None:
    adapter = get_adapter(load_config(demo_repo.root))
    (demo_repo.root / "tests" / "test_demo.py").write_text(TESTS, encoding="utf-8")
    out = adapter.cfg.out_dir
    out.mkdir(exist_ok=True)
    (out / "step_tests.xml").write_text(JUNIT, encoding="utf-8")
    add, types, other = (
        "tests.test_demo::test_add",
        "tests.test_demo::test_types",
        "tests.test_old::test_other",
    )
    assert red_ids.event(adapter, "demo", time.time() - 60) == {
        "red_ids": {
            red_ids.NO_ID: [other],
            "DEMO-E-001": [types],
            "DEMO-R-001": [add, types],
        }
    }
    assert red_ids.event(adapter, "demo", time.time() + 60) == {}


def test_stats_and_retro_show_the_ids_of_failed_gates() -> None:
    red = {"red_ids": {"DEMO-R-001": ["tests.test_demo::test_add"]}}
    events: list[dict[str, Any]] = [
        {"kind": "gate", "passed": False, "attempt": 1, "failed": ["tests"], **red},
        {"kind": "gate", "passed": False, "attempt": 2, "failed": ["tests"], **red},
        {"kind": "gate", "passed": True, **red},
        {"kind": "final_gates", "passed": False, "red_ids": {red_ids.NO_ID: ["t::x"]}},
    ]
    want = ["Failed gates with red tests, per spec ID: DEMO-R-001 2, (no spec ID) 1"]
    assert stats.feature_stats("demo", events).quality == want
    text = retro.build("demo", events).text
    assert "Failing checks: tests; red tests per spec ID: DEMO-R-001: test_add" in text
    assert "final gates failed: (not recorded); red tests per spec ID: (no spec ID): x" in text
