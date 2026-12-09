from __future__ import annotations

import pathlib

from conftest import DemoRepo, git
from framegate import gates, red_tree, report, scoped_fix, task_base
from framegate.adapters import get_adapter
from framegate.config import load_config

REL = "src/demo/__init__.py"


def start(r: DemoRepo, old: str) -> pathlib.Path:
    src = r.root / REL
    src.write_text(src.read_text(encoding="utf-8") + old, "utf-8")
    git(r.root, "add", "src")
    git(r.root, "commit", "-qm", "debt from before the task")
    assert r.af("approve-spec", "demo") == 0
    return src


def test_the_format_fix_leaves_old_lines_as_they_are(demo_repo: DemoRepo) -> None:
    src = start(demo_repo, "\n\nOLD = [1,\n       2]\n")
    adapter = get_adapter(load_config(demo_repo.root))
    src.write_text(src.read_text(encoding="utf-8") + "\n\nNEW = [3,\n       4]\n", "utf-8")
    assert "(changed lines only)" in adapter.format_fix("spec-approved/demo")
    text = src.read_text(encoding="utf-8")
    assert "OLD = [1,\n       2]" in text and "NEW = [3, 4]" in text
    assert adapter.format_left == {REL: 2} and adapter.format_beyond == {}
    assert task_base.task_base(adapter, "spec-approved/demo") == "spec-approved/demo"

    fmt = next(c for c in gates.lint_checks(adapter, "demo") if c.name == "format").run()
    assert fmt.status == "PASS" and red_tree.OLD in fmt.summary
    adapter.format_fix("spec-approved/demo")
    assert src.read_text(encoding="utf-8") == text and adapter.format_left == {REL: 2}

    red_tree.log_debt(adapter, "demo")
    events = [e for e in demo_repo.events() if e["kind"] == "format_debt"]
    assert events[-1]["left"] == {REL: 2}
    facts = report.final_facts("demo", [], {}, events, [], "", "")
    assert "## Old lint and format debt in the task's files: 1 file(s)" in facts
    assert f"- {REL}: 2 line(s)" in facts and "suggested follow-up" in facts


def test_a_file_whose_indentation_the_formatter_changes_is_formatted_whole(
    demo_repo: DemoRepo,
) -> None:
    src = start(demo_repo, "\n\ndef pick(a):\n  if a:\n    b = 1\n    return b\n  return 2\n")
    adapter = get_adapter(load_config(demo_repo.root))
    src.write_text(src.read_text(encoding="utf-8").replace("  return 2", "  return 3"), "utf-8")
    adapter.format_fix("spec-approved/demo")
    text = src.read_text(encoding="utf-8")
    assert "    if a:\n        b = 1\n        return b\n    return 3\n" in text
    assert adapter.format_beyond == {REL: 3} and adapter.format_left == {}


def test_a_partly_indented_file_is_other_code() -> None:
    old = "def f(a):\n  if a:\n    b = 1\n    return b\n  return 2\n"
    new = "def f(a):\n    if a:\n        b = 1\n        return b\n    return 2\n"
    part = "def f(a):\n  if a:\n    b = 1\n    return b\n    return 2\n"
    assert scoped_fix.merge_scoped(old, new, {5}) == part
    assert scoped_fix.same_python(old, new) and not scoped_fix.same_python(part, new)
    assert scoped_fix.same_python("x = 'a'\ny = [1,\n 2]\n", 'x = "b"\ny = [1, 2]\n')
    assert not scoped_fix.same_python("def f(:\n", "x = 1\n")


def test_a_lint_fix_that_rewrites_an_old_line_is_dropped(tmp_path: pathlib.Path) -> None:
    old = {"a.py": b"import os\nimport sys\nx = 1\n", "b.py": b"y = 1\nz = (2)\n"}
    (tmp_path / "a.py").write_bytes(b"import sys\nx = 1\n")
    (tmp_path / "b.py").write_bytes(b"y = 1\nw = 0\nz = 2\n")
    before = dict(old)
    lines: dict[str, set[int] | None] = {"a.py": {3}, "b.py": {2}}
    assert scoped_fix.after_lint(tmp_path, before, lines) == {"a.py": 1}
    assert (tmp_path / "a.py").read_bytes() == old["a.py"] and before["a.py"] == old["a.py"]
    assert before["b.py"] == b"y = 1\nw = 0\nz = 2\n" and lines == {"a.py": {3}, "b.py": {2, 3}}
