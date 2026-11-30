from __future__ import annotations

import pathlib

from conftest import git
from framegate import decision_facts, decisions, graph, state
from framegate.gates import gate_report
from test_checks import adapter_for, write
from test_step_gate import GATES, A, repo

CHANGED = A.replace("return a + b  # plain", "return _sum(a, b)").replace(
    "def neg(a: int) -> int:\n    raise NotImplementedError\n",
    "def neg(a: int) -> int:\n    return -a\n\n\n"
    "def _sum(a: int, b: int) -> int:\n    return a + b\n",
)


def test_the_graph_links_requirements_tests_steps_and_changed_code(
    tmp_path: pathlib.Path,
) -> None:
    repo(tmp_path)
    git(tmp_path, "tag", "spec-approved/f")
    a = adapter_for(tmp_path, {"gates": GATES, "protected": {"paths": []}})
    write(tmp_path, "src/pkg/a.py", CHANGED)

    g = graph.build(a, "f")
    kinds = {n["id"]: n["kind"] for n in g["nodes"]}
    assert kinds == {
        "FT-R-001": "requirement",
        "FT-R-002": "requirement",
        "tests/test_f.py::test_add": "test",
        "step 1": "step",
        "step 2": "step",
        "src/pkg/a.py::add": "code",
        "src/pkg/a.py::neg": "code",
        "src/pkg/a.py::_sum": "code",
    }
    edges = {(e["from"], e["to"], e["kind"]) for e in g["edges"]}
    assert edges == {
        ("tests/test_f.py::test_add", "FT-R-001", "proves"),
        ("step 1", "FT-R-001", "covers"),
        ("step 2", "FT-R-002", "covers"),
        ("tests/test_f.py::test_add", "src/pkg/a.py::add", "names"),
        ("src/pkg/a.py::add", "src/pkg/a.py::_sum", "uses"),
    }
    assert graph.untested(g) == ["FT-R-002"]
    assert graph.unreached(g) == ["src/pkg/a.py::neg"]
    assert graph.new_names(g) == ["src/pkg/a.py::_sum"]


def test_the_final_facts_list_decisions_new_names_and_unreached_code(
    tmp_path: pathlib.Path,
) -> None:
    repo(tmp_path)
    git(tmp_path, "tag", "spec-approved/f")
    a = adapter_for(tmp_path, {"gates": GATES, "protected": {"paths": []}})
    assert decision_facts.lines(a.cfg, "f") == []
    write(tmp_path, "src/pkg/a.py", CHANGED + "\n\nclass Pager:\n    size = 50\n")
    write(tmp_path, "src/pkg/c.py", "def max_size() -> int:\n    return 3\n")
    graph.write(a, "f")
    decisions.take(a.cfg, "f", "## Step 1\n- DEFAULT [FT-R-001]: page size is 50\n")

    assert decision_facts.lines(a.cfg, "f") == [
        "",
        "## Decisions: 1 logged, 1 without a source",
        "",
        "- D1 default [FT-R-001]: page size is 50 (no source)",
        "",
        decision_facts.ASK.format(feature="f"),
        "",
        decision_facts.NAMES,
        "- src/pkg/a.py::Pager",
        "",
        decision_facts.LOOSE,
        "- src/pkg/a.py::Pager",
        "- src/pkg/a.py::neg",
        "- src/pkg/c.py::max_size",
    ]
    decisions.take(a.cfg, "f", "## Step 1\n- NAME [none]: Pager holds the page size\n")
    assert decision_facts.NAMES not in decision_facts.lines(a.cfg, "f")


def test_every_gate_writes_the_graph(tmp_path: pathlib.Path) -> None:
    repo(tmp_path)
    git(tmp_path, "tag", "spec-approved/f")
    a = adapter_for(tmp_path, {"gates": GATES, "protected": {"paths": []}})
    state.set_reqs(a.cfg, ["FT-R-001"])
    assert graph.read(a.cfg, "f") == {"nodes": [], "edges": []}
    write(tmp_path, "src/pkg/a.py", CHANGED)

    gate_report(a, "f", "step", steps=[1])
    assert graph.read(a.cfg, "f") == graph.build(a, "f")
    assert graph.unreached(graph.read(a.cfg, "f")) == ["src/pkg/a.py::neg"]
