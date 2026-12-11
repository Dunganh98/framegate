from __future__ import annotations

import pathlib

from conftest import git, init_git
from framegate import gate_items
from framegate.checks import undeclared
from test_checks import adapter_for, write

PYPROJECT = """\
[project]
name = "pkg"
version = "0"
dependencies = ["requests", "PyYAML"]
"""


def test_a_new_import_no_dependency_file_declares_is_a_question(tmp_path: pathlib.Path) -> None:
    init_git(tmp_path)
    write(tmp_path, ".gitignore", "out/\n")
    write(tmp_path, "pyproject.toml", PYPROJECT)
    write(tmp_path, "src/pkg/__init__.py", "")
    write(tmp_path, "src/pkg/a.py", "import numpy\n\n\ndef a():\n    return numpy.pi\n")
    write(tmp_path, "src/pkg/b.py", "import os\n\n\ndef b():\n    return os.sep\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "start")
    git(tmp_path, "tag", "spec-approved/f")
    adapter = adapter_for(tmp_path, {"paths": {"src": "src"}})
    (tmp_path / "out/f").mkdir(parents=True)
    assert undeclared.found(adapter, "f") == {}

    new = "import json\nimport numpy\nimport yaml\nimport requests\nimport attrs\nimport polars\n"
    write(tmp_path, "src/pkg/b.py", new + "from pkg import a\n\n\ndef b():\n    return a\n")
    write(tmp_path, "src/pkg/c.py", "import polars\n")
    # stdlib, imported before by other code, declared (also under another spelling), own code
    assert undeclared.found(adapter, "f") == {
        "attrs": ["src/pkg/b.py"],
        "polars": ["src/pkg/b.py", "src/pkg/c.py"],
    }
    asked = undeclared.ask(adapter, "f", [])
    assert asked[0] == (
        "[dependency] The task's code imports `attrs` (src/pkg/b.py); nothing imported it "
        "before and pyproject.toml dependencies does not declare it. A: leave it: the "
        "dependency file stays as it is (default) / B: add it to the dependency file."
    )
    assert (tmp_path / "out/f/open_questions.md").read_text("utf-8").count("\n") == 2
    assert undeclared.ask(adapter, "f", asked) == []
    assert gate_items.effects(asked[0]) == {"A": "nothing", "B": "code"}
    assert undeclared.WHO in gate_items.OWN
