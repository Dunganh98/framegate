"""`framegate uses <symbol>`: every place in the source (not the tests) that reads a
function or a variable, as `file:line: line`. `test_files`: the test files that mention a
symbol (the step gate runs the existing ones of the code a task changed).

For the spec writer: a requirement that changes what an input may be (None allowed, a new
unit, another type) holds only when every use site was looked at. A search by the name's
word, with the adapter's pattern for the lines that define it (LanguageAdapter.
definition_pattern), which are listed apart. Comment lines are left out.
"""

from __future__ import annotations

import pathlib
import re
from dataclasses import dataclass, field
from typing import Any

from framegate.adapters.base import LanguageAdapter
from framegate.checks.structure import SKIP_DIRS
from framegate.config import Config


@dataclass
class Uses:
    symbol: str
    defined: list[str] = field(default_factory=list)
    read: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [f"{len(self.read)} use(s) of `{self.symbol}` in the source (tests left out):"]
        out += self.read
        if self.defined:
            out += [f"Defined or assigned ({len(self.defined)}):", *self.defined]
        return out


def source_files(cfg: Config, adapter: LanguageAdapter, only: str = "") -> list[pathlib.Path]:
    """The source files under [paths] src (`only`: under that file or folder), without the
    test folders."""
    suffixes = tuple(adapter.source_suffixes)
    tests = [(cfg.root / t).resolve() for t in (cfg.paths.tests, cfg.paths.review_tests)]
    starts = [cfg.root / only] if only else [cfg.root / r for r in cfg.src_roots]
    found: set[pathlib.Path] = set()
    for start in starts:
        files = [start] if start.is_file() else start.rglob("*") if start.is_dir() else []
        for p in files:
            if not p.is_file() or (suffixes and not p.name.endswith(suffixes)):
                continue
            rel = p.relative_to(cfg.root)
            if SKIP_DIRS & set(rel.parts[:-1]) or any(t in p.resolve().parents for t in tests):
                continue
            found.add(p)
    return sorted(found)


def find(cfg: Config, adapter: LanguageAdapter, symbol: str, only: str = "") -> Uses:
    name = re.split(r"[.:]+", symbol.strip().rstrip("()"))[-1]
    out = Uses(name)
    if not re.fullmatch(r"\w+", name):
        return out
    word = re.compile(rf"(?<![\w]){re.escape(name)}(?![\w])")
    pattern = adapter.definition_pattern(name)
    defines = re.compile(pattern) if pattern else None
    comment = tuple(adapter.comment_prefixes)
    for p in source_files(cfg, adapter, only):
        rel = p.relative_to(cfg.root).as_posix()
        text = p.read_text(encoding="utf-8", errors="replace")
        for n, line in enumerate(text.splitlines(), 1):
            if not word.search(line) or (comment and line.lstrip().startswith(comment)):
                continue
            hit = f"{rel}:{n}: {line.strip()}"
            (out.defined if defines and defines.search(line) else out.read).append(hit)
    return out


def test_files(cfg: Config, adapter: LanguageAdapter, symbols: list[str]) -> dict[str, list[str]]:
    """Test file under [paths] tests (the review tests left out) -> the `symbols` it
    mentions as words (comment lines left out)."""
    names = [s for s in symbols if re.fullmatch(r"\w+", s)]
    start = cfg.root / cfg.paths.tests
    if not names or not start.is_dir():
        return {}
    word = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, names))})(?!\w)")
    review = (cfg.root / cfg.paths.review_tests).resolve()
    suffixes = tuple(adapter.source_suffixes)
    comment = tuple(adapter.comment_prefixes)
    found: dict[str, list[str]] = {}
    for p in sorted(start.rglob("*")):
        rel = p.relative_to(cfg.root)
        if not p.is_file() or (suffixes and not p.name.endswith(suffixes)):
            continue
        if SKIP_DIRS & set(rel.parts[:-1]) or review in p.resolve().parents:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        lines = [x for x in text.splitlines() if not (comment and x.lstrip().startswith(comment))]
        hit = sorted(set(word.findall("\n".join(lines))))
        if hit:
            found[rel.as_posix()] = hit
    return found


def run(cfg: Config, args: Any) -> int:
    from framegate.adapters import get_adapter

    for line in find(cfg, get_adapter(cfg), args.symbol, args.file).lines():
        print(line)
    return 0
