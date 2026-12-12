from __future__ import annotations

import pathlib

from conftest import git, init_git
from framegate import defaults, gate_items
from framegate.adapters.base import TestCase
from framegate.checks import old_tests
from test_checks import adapter_for, write

SRC = "def clamp(x):\n    return max(0, x)\n"
TESTS = """\
from pkg.a import clamp


def test_a_negative_is_zero():
    assert clamp(-1) == 0


def test_a_float_is_kept():
    assert clamp(1.5) == 1.5
"""
NEW_SRC = "def clamp(x):\n    return max(0, int(x))\n"
NEW_TESTS = TESTS.replace("clamp(1.5) == 1.5", "clamp(1) == 1")


def test_an_old_test_that_fails_on_the_result_is_a_question(tmp_path: pathlib.Path) -> None:
    init_git(tmp_path)
    write(tmp_path, ".gitignore", "out/\n")
    write(tmp_path, "pyproject.toml", '[tool.pytest.ini_options]\npythonpath = ["src"]\n')
    write(tmp_path, "src/pkg/__init__.py", "")
    write(tmp_path, "src/pkg/a.py", SRC)
    write(tmp_path, "tests/test_a.py", TESTS)
    write(tmp_path, "tests/test_b.py", "def test_b():\n    assert True\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "start")
    adapter = adapter_for(tmp_path, {"paths": {"src": "src"}})
    assert old_tests.failing(adapter, "f", "HEAD") is None  # no test file changed

    write(tmp_path, "tests/test_a.py", NEW_TESTS)
    assert old_tests.failing(adapter, "f", "HEAD") == []  # the old form still passes
    write(tmp_path, "src/pkg/a.py", NEW_SRC)
    found = old_tests.failing(adapter, "f", "HEAD")
    assert found is not None and [c.name for c in found] == ["tests.test_a::test_a_float_is_kept"]
    assert not list(tmp_path.glob("tests/*fgold*"))
    q = old_tests.question(adapter.cfg, "f", found)
    assert q.startswith("1 existing test(s) the task changed fail on the result in the form")
    assert "tests.test_a::test_a_float_is_kept (assert 1 == 1.5" in q
    assert q.endswith("No default: choose.")
    assert old_tests.WHO in gate_items.OWN and old_tests.is_question(f"[old tests] {q}")


def test_an_old_test_the_spec_lists_as_changing_is_asked_with_a_default(
    tmp_path: pathlib.Path,
) -> None:
    adapter = adapter_for(tmp_path, {"paths": {"src": "src"}})
    name = "tests.test_a::test_a_float_is_kept"
    assert not old_tests.listed(adapter.cfg, "f", name)
    spec = "## Test data and fixtures\n- `tests/test_a.py::test_a_float_is_kept`: ints now\n"
    spec += "- `tests/test_a.py::test_a_negative_is_zero` (unchanged)\n"
    write(tmp_path, "specs/f/requirements.md", spec)
    assert old_tests.listed(adapter.cfg, "f", name)
    assert not old_tests.listed(adapter.cfg, "f", "tests.test_a::test_a_negative_is_zero")
    assert not old_tests.listed(adapter.cfg, "f", "tests.test_ab::test_a_float_is_kept")
    case = TestCase(name, "failed", "assert 1 == 1.5")
    q = old_tests.question(adapter.cfg, "f", [case])
    assert q.startswith("1 existing test(s) the spec names as changing fail on the result")
    assert defaults.default_option(f"[old tests] {q}")[0] == "A"
    other = TestCase("tests.test_a::test_a_negative_is_zero", "failed", "boom")
    q = old_tests.question(adapter.cfg, "f", [case, other])
    assert f"(assert 1 == 1.5; {old_tests.NAMED})" in q and "(boom)" in q
    assert q.endswith(defaults.NO_DEFAULT)
