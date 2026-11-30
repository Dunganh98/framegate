from __future__ import annotations

import importlib.metadata
import json
import os
import pathlib
import shutil
import sys

FOLDER = "tool"
BIN = "Scripts" if os.name == "nt" else "bin"
GUARD = "framegate-replay-guard"


def folder(py: pathlib.Path) -> pathlib.Path:
    return py.parents[3] / FOLDER / BIN


def python(py: pathlib.Path) -> str:
    return str(folder(py) / ("python.exe" if os.name == "nt" else "python"))


def path(py: pathlib.Path, base: str) -> str:
    return os.pathsep.join([str(py.parent), str(folder(py)), base])


def commands(sandbox: pathlib.Path, source: str) -> list[list[str]]:
    target = sandbox.parent / FOLDER
    tool = str(target / BIN / ("python.exe" if os.name == "nt" else "python"))
    uv = shutil.which("uv")
    if uv:
        venv = [uv, "venv", "-q", "--seed", "--python", sys.executable, str(target)]
        return [venv, [uv, "pip", "install", "-q", "--python", tool, source]]
    venv = [sys.executable, "-m", "venv", str(target)]
    return [venv, [tool, "-m", "pip", "install", "-q", source]]


def source() -> str:
    import framegate
    from framegate.preflight import SOURCE_URL

    root = pathlib.Path(framegate.__file__).resolve().parents[2]
    if (root / "pyproject.toml").is_file() and (root / "src" / "framegate").is_dir():
        return str(root)
    try:
        origin = json.loads(
            importlib.metadata.distribution("framegate").read_text("direct_url.json") or ""
        )
        vcs = origin.get("vcs_info")
        return f"{vcs['vcs']}+{origin['url']}@{vcs['commit_id']}" if vcs else str(origin["url"])
    except (importlib.metadata.PackageNotFoundError, ValueError, KeyError, AttributeError):
        return f"git+{SOURCE_URL}@v{framegate.__version__}"
