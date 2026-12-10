from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
from collections.abc import Callable, Iterable
from typing import Any

from framegate import pycheck
from framegate.adapters.base import Check, CheckResult, LanguageAdapter
from framegate.checks import frame_diff
from framegate.checks.existing_members import base_ref
from framegate.state import GitError, git

FILE = "passed_code.json"
REUSED = "not run again: it passed on this code (since then only comments or docstrings changed)"
NO_CODE = "SKIPPED: the fix changed comments or docstrings only; there is no new line to measure"
#: a source file as code, by suffix: two texts with the same stamp run the same
STAMPS: dict[str, Callable[[str], str]] = {".py": pycheck.code_stamp}


def tier(check: Check) -> int:
    if check.last:
        return 2
    if check.slow:
        return 3 if check.needs_green else 1
    return 0


def stamp(adapter: LanguageAdapter, rel: str, ref: str | None = None) -> str | None:
    cfg = adapter.cfg
    if ref is None:
        path = cfg.root / rel
        if not path.is_file():
            return None
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        try:
            text = git(cfg, "show", f"{ref}:{rel}")
        except GitError:
            return None
    as_code = STAMPS.get(pathlib.PurePosixPath(rel).suffix) if cfg.in_src(rel) else None
    return as_code(text) if as_code else text


def digest(adapter: LanguageAdapter, base: str, more: Iterable[str] = ()) -> str:
    h = hashlib.sha256()
    for rel in sorted(frame_diff.changed_files(adapter.cfg, base)[0]):
        h.update(f"{rel}\0{stamp(adapter, rel)}\0".encode("utf-8", "replace"))
    for text in more:
        h.update(f"{text}\0".encode("utf-8", "replace"))
    return h.hexdigest()


def same_code_since(adapter: LanguageAdapter, base: str) -> bool:
    cfg = adapter.cfg
    changed = [f for f in frame_diff.changed_files(cfg, base)[0] if cfg.in_src(f)]
    return all(stamp(adapter, f) == stamp(adapter, f, base) for f in changed)


def reuse(
    adapter: LanguageAdapter,
    feature: str,
    name: str,
    base: str,
    run: Callable[[], CheckResult],
    more: Iterable[str] = (),
) -> CheckResult:
    path = adapter.cfg.feature_out(feature) / FILE
    try:
        key = digest(adapter, base, more)
        passed = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (GitError, OSError, ValueError):
        return run()
    if passed.get(name) == key:
        return CheckResult("PASS", REUSED, summary=REUSED)
    res = run()
    if res.status == "PASS":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({**passed, name: key}), encoding="utf-8")
    return res


def once(run: Callable[..., CheckResult]) -> Callable[..., CheckResult]:
    def wrapped(adapter: LanguageAdapter, feature: str, *args: Any) -> CheckResult:
        base = base_ref(adapter, feature) or frame_diff.approved_tag(feature)
        more = [json.dumps(args, default=str, sort_keys=True)]
        return reuse(
            adapter, feature, run.__name__, base, lambda: run(adapter, feature, *args), more
        )

    return wrapped


def no_code(adapter: LanguageAdapter, base: str, check: Check) -> Check:
    def run() -> CheckResult:
        try:
            same = same_code_since(adapter, base)
        except GitError:
            same = False
        return CheckResult("SKIPPED", NO_CODE) if same else check.run()

    return dataclasses.replace(check, run=run)
