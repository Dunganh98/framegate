from __future__ import annotations

import pathlib
import re
import sys

import framegate
from framegate import plugin_pkg
from framegate.replay import tool_env

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLUGIN = ROOT / plugin_pkg.FOLDER


def test_the_plugin_package_is_the_tool_s_plugin_at_its_version_for_any_python() -> None:
    own = (ROOT / "src/framegate/pytest_plugin.py").read_text(encoding="utf-8")
    assert (PLUGIN / f"{plugin_pkg.MODULE}.py").read_text(encoding="utf-8") == own
    meta = (PLUGIN / "pyproject.toml").read_text(encoding="utf-8")
    assert f'name = "{plugin_pkg.DIST}"' in meta and f'version = "{framegate.__version__}"' in meta
    assert f'framegate = "{plugin_pkg.MODULE}"' in meta
    floor = re.search(r'requires-python = ">=3\.(\d+)"', meta)
    assert floor is not None and int(floor.group(1)) <= 8


def test_a_project_has_the_plugin_from_either_package() -> None:
    assert plugin_pkg.present({plugin_pkg.MODULE}.__contains__)
    assert plugin_pkg.present({plugin_pkg.OLD}.__contains__)
    assert not plugin_pkg.present({"pytest"}.__contains__)
    has = plugin_pkg.checker({plugin_pkg.OLD, "pytest"}.__contains__)
    assert has(plugin_pkg.MODULE) and has("pytest") and not has("ruff")


def test_the_old_package_is_never_removed_from_framegate_s_own_environment(
    tmp_path: pathlib.Path,
) -> None:
    both = {plugin_pkg.MODULE, plugin_pkg.OLD}.__contains__
    pip = [sys.executable, "-m", "pip"]
    assert plugin_pkg.drop_old(sys.executable, tmp_path, both, pip) is False
    assert (
        plugin_pkg.drop_old(sys.executable, tmp_path, {plugin_pkg.MODULE}.__contains__, pip)
        is False
    )


def test_the_plugin_requirement_follows_where_framegate_comes_from(tmp_path: pathlib.Path) -> None:
    assert plugin_pkg.requirement(tmp_path) == (str(tmp_path / "pytest-plugin"),)
    assert plugin_pkg.from_source(str(tmp_path)) == str(tmp_path / "pytest-plugin")
    url = "git+https://example.org/x@abc"
    assert plugin_pkg.from_source(url) == f"framegate-pytest @ {url}#subdirectory=pytest-plugin"


def test_a_replay_run_finds_the_project_s_python_first_then_the_tool(
    tmp_path: pathlib.Path,
) -> None:
    py = tmp_path / "run" / "sandbox" / ".venv" / tool_env.BIN / "python"
    tool = tmp_path / "run" / "tool" / tool_env.BIN
    assert tool_env.path(py, "rest").split(tool_env.os.pathsep) == [
        str(py.parent),
        str(tool),
        "rest",
    ]
    assert pathlib.Path(tool_env.python(py)).parent == tool
    venv, install = tool_env.commands(py.parents[2], "source")
    assert str(tmp_path / "run" / "tool") in venv and install[-1] == "source"
