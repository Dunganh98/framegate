from __future__ import annotations

import os
import pathlib
import sys
from collections.abc import Callable

from framegate import SOURCE_URL, __version__
from framegate.adapters.base import run_command

#: the folder of this repository that holds the plugin's own package, and its names
FOLDER = "pytest-plugin"
DIST = "framegate-pytest"
MODULE = "framegate_pytest"
#: the whole tool in a project's interpreter brings the plugin too (an install of old)
OLD = "framegate"
NAMES = frozenset({OLD, DIST})
VERSION = (
    "import importlib.metadata as m\n"
    f"for n in ({DIST!r}, {OLD!r}):\n"
    "    try:\n"
    "        print(m.version(n))\n"
    "        break\n"
    "    except m.PackageNotFoundError:\n"
    "        pass\n"
)
PREFIX = "import sys; print(sys.prefix)"


def requirement(src: pathlib.Path | None) -> tuple[str, ...]:
    if src is not None:
        return (str(src / FOLDER),)
    return (f"{DIST} @ git+{SOURCE_URL}@v{__version__}#subdirectory={FOLDER}",)


def from_source(source: str) -> str:
    if os.path.isdir(source):
        return str(pathlib.Path(source) / FOLDER)
    return f"{DIST} @ {source}#subdirectory={FOLDER}"


def present(has_module: Callable[[str], bool]) -> bool:
    return has_module(MODULE) or has_module(OLD)


def checker(has_module: Callable[[str], bool]) -> Callable[[str], bool]:
    return lambda module: present(has_module) if module == MODULE else has_module(module)


def version(python: str, root: pathlib.Path) -> str:
    code, out = run_command([python, "-c", VERSION], root)
    return out.strip().splitlines()[-1].strip() if code == 0 and out.strip() else ""


def drop_old(
    python: str, root: pathlib.Path, has_module: Callable[[str], bool], installer: list[str] | None
) -> bool:
    if installer is None or not (has_module(MODULE) and has_module(OLD)):
        return False
    code, out = run_command([python, "-c", PREFIX], root)
    own = os.path.normcase(out.strip().splitlines()[-1]) if code == 0 and out.strip() else ""
    if not own or own == os.path.normcase(sys.prefix):
        return False
    target = [] if installer[0] == python else ["--python", python]
    yes = ["-y"] if installer[0] == python else []
    return run_command([*installer, "uninstall", *yes, *target, OLD], root)[0] == 0


TOOL = f"framegate @ git+{SOURCE_URL}@v{__version__}"
