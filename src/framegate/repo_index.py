from __future__ import annotations

import hashlib
import json
import pathlib
from collections.abc import Callable
from typing import Any

from framegate import uses
from framegate.adapters import python_index
from framegate.adapters.base import LanguageAdapter
from framegate.config import Config

FILE = "repo_index.json"
Index = dict[str, Any]
PARSERS: dict[str, Callable[[str], dict[str, Any] | None]] = {".py": python_index.parse}
DECLARED: dict[str, Callable[[pathlib.Path], dict[str, str]]] = {".py": python_index.declared}


def _files(cfg: Config, adapter: LanguageAdapter) -> dict[pathlib.Path, bool]:
    found = dict.fromkeys(uses.source_files(cfg, adapter), False)
    tests = cfg.root / cfg.paths.tests
    for p in sorted(tests.rglob("*")) if tests.is_dir() else []:
        if p.is_file() and not uses.SKIP_DIRS & set(p.relative_to(cfg.root).parts[:-1]):
            found[p] = True
    return {p: test for p, test in found.items() if p.suffix in PARSERS}


def _load(cfg: Config) -> Index:
    try:
        data = json.loads((cfg.out_dir / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def refresh(cfg: Config, adapter: LanguageAdapter) -> Index:
    old = _load(cfg).get("files", {})
    files: dict[str, Any] = {}
    suffixes: set[str] = set()
    for path, test in _files(cfg, adapter).items():
        rel = path.relative_to(cfg.root).as_posix()
        raw = path.read_bytes()
        digest = hashlib.sha1(raw, usedforsecurity=False).hexdigest()
        entry = old.get(rel)
        if not entry or entry.get("hash") != digest:
            parsed = PARSERS[path.suffix](raw.decode("utf-8", errors="replace"))
            if parsed is None:
                continue
            entry = {"hash": digest, "test": test, **parsed}
        files[rel] = entry
        suffixes.add(path.suffix)
    declared: dict[str, str] = {}
    for suffix in sorted(suffixes):
        declared.update(DECLARED[suffix](cfg.root))
    index = {"files": files, "declared": declared}
    path = cfg.out_dir / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8", newline="\n")
    return index


def _short(name: str) -> str:
    return name.rsplit(".", 1)[-1]


def defined(index: Index, name: str) -> list[tuple[str, dict[str, Any]]]:
    return [
        (rel, s)
        for rel, entry in index.get("files", {}).items()
        for s in entry["symbols"]
        if name in (s["name"], _short(s["name"]))
    ]


def users(index: Index, name: str, tests: bool) -> list[str]:
    return [
        f"{rel}::{s['name']}"
        for rel, entry in index.get("files", {}).items()
        if entry["test"] == tests
        for s in entry["symbols"]
        if _short(name) in s["refs"]
    ]


def importers(index: Index, module: str) -> list[str]:
    files = index.get("files", {})
    return [rel for rel, entry in files.items() if module in entry["imports"]]
