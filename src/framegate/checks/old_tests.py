from __future__ import annotations

import pathlib
import re

from framegate import defaults, unrunnable
from framegate.adapters.base import LanguageAdapter, TestCase
from framegate.checks import named_tests
from framegate.config import Config
from framegate.state import GitError, git

WHO = "old tests"
REPORT = "old_tests.xml"
MAX_NAMES = 8
ASK = (
    " A: meant: what they proved goes with this task / B: not meant: the code keeps that "
    "behaviour too (redo; say which tests)."
)
ASK_NAMED = ASK.replace(" / B:", " (default) / B:")
NAMED = "the spec names it as changing"
#: marks the copy of a test file's old text (LanguageAdapter.old_form_path)
MARK = "fgold"


def changed_files(adapter: LanguageAdapter, base: str) -> dict[str, str]:
    cfg = adapter.cfg
    tests = cfg.paths.tests.rstrip("/")
    review = cfg.paths.review_tests.rstrip("/") + "/"
    try:
        out = git(cfg, "diff", "--name-only", "--diff-filter=M", base, "--", tests)
    except GitError:
        return {}
    found = {}
    for rel in out.split():
        copy = None if rel.startswith(review) else adapter.old_form_path(rel)
        if copy:
            found[rel] = copy
    return found


def _original(name: str) -> str:
    return re.sub(rf"_{MARK}\b|\b{MARK}_", "", name)


def listed(cfg: Config, feature: str, name: str) -> bool:
    def has(word: str) -> bool:
        return bool(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", name))

    return any(
        not same and has(pathlib.PurePosixPath(rel).stem) and all(map(has, names))
        for rel, names, same in named_tests.named(cfg, feature)
    )


def failing(adapter: LanguageAdapter, feature: str, base: str) -> list[TestCase] | None:
    cfg = adapter.cfg
    files = changed_files(adapter, base)
    written: list[pathlib.Path] = []
    try:
        for rel, copy in files.items():
            path = cfg.root / copy
            if path.exists():
                continue
            try:
                path.write_text(git(cfg, "show", f"{base}:{rel}"), encoding="utf-8", newline="")
            except GitError:
                continue
            written.append(path)
        if not written:
            return None
        paths = [p.relative_to(cfg.root).as_posix() for p in written]
        run = adapter.run_tests(paths=paths, junit=cfg.feature_out(feature) / REPORT)
    finally:
        for path in written:
            path.unlink(missing_ok=True)
    if run.cases is None:
        return None
    return [
        TestCase(_original(c.name), c.outcome, c.message)
        for c in run.cases
        if c.outcome in ("failed", "error") and unrunnable.entry_of(cfg, _original(c.name)) is None
    ]


def question(cfg: Config, feature: str, cases: list[TestCase]) -> str:
    named = [listed(cfg, feature, c.name) for c in cases]
    shown = [
        f"{c.name} ({(c.message.strip().splitlines() or ['no message'])[0][:120]}"
        f"{'; ' + NAMED if own and not all(named) else ''})"
        for c, own in list(zip(cases, named, strict=True))[:MAX_NAMES]
    ]
    more = f"; and {len(cases) - MAX_NAMES} more" if len(cases) > MAX_NAMES else ""
    what = "the spec names as changing" if all(named) else "the task changed"
    return (
        f"{len(cases)} existing test(s) {what} fail on the result in the form they "
        f"had before the task: {'; '.join(shown)}{more}. The task's tests no longer prove what "
        f"these proved.{ASK_NAMED if all(named) else ASK + ' ' + defaults.NO_DEFAULT}"
    )


def is_question(q: str) -> bool:
    return q.startswith(f"[{WHO}] ")
