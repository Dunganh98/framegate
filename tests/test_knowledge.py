from __future__ import annotations

import pathlib

import pytest

from framegate import cli, decisions, graph, know, knowledge, repo_index
from framegate.adapters import get_adapter
from framegate.config import parse_config

CORE = """\
import requests
from pkg import util

LIMIT = 3


def scale(value: int, factor: int = LIMIT) -> int:
    return util.clip(value * factor)


class Box:
    def grow(self) -> int:
        return scale(2)
"""
TEST = "from pkg.core import scale\n\n\ndef test_scale():\n    assert scale(1) == 3\n"
TOML = '[project]\nname = "pkg"\ndependencies = ["Requests>=2", "numpy"]\n'


def project(root: pathlib.Path) -> None:
    files = {
        "src/pkg/core.py": CORE,
        "tests/test_core.py": TEST,
        "pyproject.toml": TOML,
        "framegate.toml": '[project]\nlanguage = "python"\n[paths]\nsrc = "src"\n',
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


def test_records_of_one_kind_are_replaced_and_the_others_stay(tmp_path: pathlib.Path) -> None:
    cfg = parse_config(tmp_path, {})
    assert knowledge.read(cfg, "f") == []
    fact = knowledge.Record(knowledge.REPO, ["code:src/a.py::add"], knowledge.IS, source="code")
    knowledge.replace(cfg, "f", graph.KINDS, [fact])
    decisions.add(cfg, "f", "default", "page size is 50", "code", "src/a.py:3", ["FT-R-001"])
    knowledge.replace(cfg, "f", graph.KINDS, [])

    rows = knowledge.read(cfg, "f")
    assert [r.kind for r in rows] == [knowledge.DECISION]
    assert rows[0].subjects == ["req:FT-R-001"]
    assert knowledge.about(rows, "ft-r-001") == rows
    assert knowledge.line(rows[0]) == (
        "- D1 decision [req:FT-R-001] default: page size is 50 (code src/a.py:3)"
    )
    assert decisions.read(cfg, "f")[0].ref == "src/a.py:3"


def test_a_graph_survives_the_store() -> None:
    g: graph.Graph = {
        "nodes": [
            {"id": "FT-R-001", "kind": "requirement", "text": "adds"},
            {"id": "tests/test_f.py::test_add", "kind": "test"},
            {"id": "step 1", "kind": "step", "text": "add"},
            {"id": "src/a.py::add", "kind": "code", "new": ""},
            {"id": "src/a.py::_sum", "kind": "code", "new": "yes"},
        ],
        "edges": [
            {"from": "tests/test_f.py::test_add", "to": "FT-R-001", "kind": "proves"},
            {"from": "step 1", "to": "FT-R-001", "kind": "covers"},
            {"from": "src/a.py::add", "to": "src/a.py::_sum", "kind": "uses"},
        ],
    }
    rows = graph.records(g)
    assert graph.from_records(rows) == g
    assert rows[2].subjects == ["step:1"]
    assert (rows[6].kind, rows[6].source) == (knowledge.SPEC, "task")


def test_the_index_holds_symbols_imports_and_declared_libraries(tmp_path: pathlib.Path) -> None:
    project(tmp_path)
    cfg = parse_config(tmp_path, {"paths": {"src": "src"}})
    index = repo_index.refresh(cfg, get_adapter(cfg))

    core = index["files"]["src/pkg/core.py"]
    assert core["imports"] == ["pkg", "requests"]
    assert [s["name"] for s in core["symbols"]] == ["LIMIT", "scale", "Box", "Box.grow"]
    assert core["symbols"][1]["signature"] == "def scale(value: int, factor: int=LIMIT) -> int"
    assert index["declared"] == {
        "requests": "pyproject.toml dependencies",
        "numpy": "pyproject.toml dependencies",
    }
    assert repo_index.users(index, "scale", tests=False) == ["src/pkg/core.py::Box.grow"]
    assert repo_index.users(index, "scale", tests=True) == ["tests/test_core.py::test_scale"]

    (tmp_path / "src/pkg/core.py").write_text("def scale():\n    return 1\n", encoding="utf-8")
    again = repo_index.refresh(cfg, get_adapter(cfg))
    assert again["files"]["tests/test_core.py"] == index["files"]["tests/test_core.py"]
    assert [s["name"] for s in again["files"]["src/pkg/core.py"]["symbols"]] == ["scale"]


def test_know_answers_for_a_symbol_a_file_and_a_library(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project(tmp_path)
    cfg = parse_config(tmp_path, {"paths": {"src": "src"}})
    decisions.add(cfg, "f", "name", "scale keeps its name", spec_ids=["FT-R-001"])
    row = knowledge.Record(knowledge.REPO, ["code:src/pkg/core.py::scale"], knowledge.IS)
    knowledge.replace(cfg, "f", graph.KINDS, [row])

    assert know.lines(cfg, "code:src/pkg/core.py::scale", "f") == [
        "Records of f (1):",
        "- repo fact [code:src/pkg/core.py::scale]",
        "Defined (1):",
        "- src/pkg/core.py:7: def scale(value: int, factor: int=LIMIT) -> int",
        "Used by (1):",
        "- src/pkg/core.py::Box.grow",
        "Tests that name it (1):",
        "- tests/test_core.py::test_scale",
    ]
    assert know.lines(cfg, "requests") == [
        "Dependency requests: declared in pyproject.toml dependencies",
        "Imported by (1):",
        "- src/pkg/core.py",
    ]
    assert know.lines(cfg, "pkg")[0] == "Dependency pkg: not declared"
    assert know.lines(cfg, "nowhere") == ["Nothing known about nowhere."]

    monkeypatch.chdir(tmp_path)
    assert cli.main(["know", "src/pkg/core.py"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "src/pkg/core.py imports: pkg, requests"
    assert out[1] == "src/pkg/core.py defines (4):"


def test_a_project_in_another_language_is_not_indexed(tmp_path: pathlib.Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.cs").write_text("class A {}\n", encoding="utf-8")
    cfg = parse_config(tmp_path, {"project": {"language": "dotnet"}, "paths": {"src": "src"}})
    assert know.lines(cfg, "A") == [know.NOT_INDEXED]
