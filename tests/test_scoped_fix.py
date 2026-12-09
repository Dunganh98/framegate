from __future__ import annotations

import pathlib

import pytest

from conftest import DemoRepo, git
from framegate import red_tree, report, scoped_fix
from framegate.adapters import get_adapter
from framegate.adapters.python import PythonAdapter
from framegate.config import load_config
from framegate.state import log_event

REL = "src/demo/__init__.py"


def test_the_formatter_formats_the_file_whole_and_proves_the_same_code(
    demo_repo: DemoRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = demo_repo
    src = r.root / REL
    src.write_text(src.read_text(encoding="utf-8") + "\n\nOLD = [1,\n       2]\n", "utf-8")
    git(r.root, "add", "src")
    git(r.root, "commit", "-qm", "debt from before the task")
    assert r.af("approve-spec", "demo") == 0
    adapter = get_adapter(load_config(r.root))
    src.write_text(src.read_text(encoding="utf-8") + "\n\nNEW = [3,\n       4]\n", "utf-8")
    adapter.format_fix("spec-approved/demo")
    text = src.read_text(encoding="utf-8")
    assert "OLD = [1, 2]" in text and "NEW = [3, 4]" in text
    assert adapter.format_beyond == {REL: 2} and not adapter.format_unproven

    monkeypatch.setattr(PythonAdapter, "same_code", staticmethod(lambda one, other: False))
    src.write_text(text + "\n\nMORE = [5,\n        6]\n", "utf-8")
    adapter.format_fix("spec-approved/demo")
    assert "MORE = [5, 6]" in src.read_text(encoding="utf-8")
    assert list(adapter.format_unproven) == [REL]
    red_tree.log_debt(adapter, "demo")
    note = red_tree.formatted_note(adapter.cfg, "demo")
    assert "Not proven the same code after formatting" in note and REL in note


def test_the_reviewers_note_and_the_facts_list_what_the_gates_did(demo_repo: DemoRepo) -> None:
    cfg = load_config(demo_repo.root)
    assert red_tree.formatted_note(cfg, "demo") == ""
    log_event(cfg, "demo", "format_debt", files={"src/a.py": 20}, left={"src/b.py": 3})
    note = red_tree.formatted_note(cfg, "demo")
    assert "src/a.py (20 lines)" in note and "do not explain a failure" in note
    assert "Not proven" not in note
    events = [e for e in demo_repo.events() if e["kind"] == "format_debt"]
    facts = report.final_facts("demo", [], {}, events, [], "", "")
    assert "## Old lint findings in the task's files: 1 file(s)" in facts
    assert "- src/b.py: 3 line(s)" in facts and "suggested follow-up" in facts


def test_the_same_python_code() -> None:
    old = "def f(a):\n  if a:\n    b = 1\n    return b\n  return 2\n"
    new = "def f(a):\n    if a:\n        b = 1\n        return b\n    return 2\n"
    part = "def f(a):\n  if a:\n    b = 1\n    return b\n    return 2\n"
    assert scoped_fix.merge_scoped(old, new, {5}) == part
    assert scoped_fix.same_python(new, old) and not scoped_fix.same_python(part, new)
    assert scoped_fix.same_python('x = "b"\ny = [1, 2]\n', "x = 'a'\ny = [1,\n 2]\n")
    assert not scoped_fix.same_python("def f(:\n", "x = 1\n")
    assert scoped_fix.same_python("x = 1\n", "def f(:\n")  # the input does not parse: not known


def test_a_lint_fix_that_rewrites_an_old_line_is_dropped(tmp_path: pathlib.Path) -> None:
    old = {"a.py": b"import os\nimport sys\nx = 1\n", "b.py": b"y = 1\nz = (2)\n"}
    (tmp_path / "a.py").write_bytes(b"import sys\nx = 1\n")
    (tmp_path / "b.py").write_bytes(b"y = 1\nw = 0\nz = 2\n")
    before = dict(old)
    lines: dict[str, set[int] | None] = {"a.py": {3}, "b.py": {2}}
    assert scoped_fix.after_lint(tmp_path, before, lines) == {"a.py": 1}
    assert (tmp_path / "a.py").read_bytes() == old["a.py"] and before["a.py"] == old["a.py"]
    assert before["b.py"] == b"y = 1\nw = 0\nz = 2\n" and lines == {"a.py": {3}, "b.py": {2, 3}}
