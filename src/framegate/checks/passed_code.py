from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import pathlib
from collections.abc import Callable, Collection, Iterable
from typing import Any

from framegate import pycheck, suite_run
from framegate.adapters.base import Check, CheckResult, LanguageAdapter
from framegate.checks import frame_diff
from framegate.checks.existing_members import base_ref
from framegate.config import CONFIG_FILE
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


TREE_FILE = "passed_tree.json"
UNCHANGED = "unchanged since {gate}: not run again"


def tree_stamp(adapter: LanguageAdapter, feature: str) -> str:
    """What a check of the whole tree depends on: its content (suite_run.tree_key), the
    specs, framegate.toml, the approval markers and the tools. "" = not known."""
    cfg = adapter.cfg
    tree = suite_run.tree_key(cfg)
    if not tree:
        return ""
    h = hashlib.sha256(f"{tree}\0{adapter.env_stamp()}\0".encode())
    for tag in (frame_diff.approved_tag(feature), f"spec-approved/{feature}"):
        try:
            h.update(git(cfg, "rev-parse", "--verify", "-q", tag).encode())
        except GitError:
            h.update(b"\0")
    specs = cfg.root / cfg.paths.specs
    for path in [cfg.root / CONFIG_FILE, *sorted(specs.rglob("*"))]:
        if path.is_file():
            h.update(path.relative_to(cfg.root).as_posix().encode() + b"\0" + path.read_bytes())
    return h.hexdigest()


def same_tree(
    adapter: LanguageAdapter,
    feature: str,
    gate: str,
    reuse: bool,
    checks: list[Check],
    names: Collection[str],
) -> list[Check]:
    """The `names` checks record the tree they passed on (in `gate`); with `reuse`, one that
    passed on the tree as it is now is not run again."""
    path = adapter.cfg.feature_out(feature) / TREE_FILE
    stamps: list[str] = []

    def run(check: Check) -> CheckResult:
        if not stamps:  # once per gate: no check changes the tree
            try:
                stamps.append(tree_stamp(adapter, feature))
            except (GitError, OSError):
                stamps.append("")
        try:
            passed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            passed = {}
        last = passed.get(check.name) or {}
        if reuse and stamps[0] and last.get("key") == stamps[0]:
            text = UNCHANGED.format(gate=last.get("gate"))
            return CheckResult("PASS", text, summary=text)
        res = check.run()
        if stamps[0] and res.status == "PASS":
            path.parent.mkdir(parents=True, exist_ok=True)
            passed[check.name] = {"key": stamps[0], "gate": gate}
            path.write_text(json.dumps(passed), encoding="utf-8")
        return res

    return [
        dataclasses.replace(c, run=functools.partial(run, c)) if c.name in names else c
        for c in checks
    ]


def no_code(adapter: LanguageAdapter, base: str, check: Check) -> Check:
    def run() -> CheckResult:
        try:
            same = same_code_since(adapter, base)
        except GitError:
            same = False
        return CheckResult("SKIPPED", NO_CODE) if same else check.run()

    return dataclasses.replace(check, run=run)
