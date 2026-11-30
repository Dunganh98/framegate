from __future__ import annotations

import contextlib
from collections.abc import Callable, Sequence

from framegate import decision_facts, decisions, graph
from framegate.adapters.base import LanguageAdapter
from framegate.checks import step_notes
from framegate.config import Config

Waiting = Callable[[str], contextlib.AbstractContextManager[None]]
NOTES = (
    "\n\nNotes of the step gates (not failures): {path}. Lines no test of "
    "the feature runs, and comments beside changed code that may be out of date."
)


def refresh(adapter: LanguageAdapter, feature: str) -> None:
    graph.write(adapter, feature)
    review = adapter.cfg.feature_out(feature) / "review.md"
    if review.is_file():
        decisions.judge(adapter.cfg, feature, review.read_text(encoding="utf-8"))


def notes(
    adapter: LanguageAdapter,
    feature: str,
    scope: str,
    steps: Sequence[int],
    green: bool,
    waiting: Waiting,
) -> list[str]:
    if not feature:
        return []
    with contextlib.suppress(Exception):
        refresh(adapter, feature)
    if scope != "step" or not steps or not green:
        return []
    try:
        with waiting("step notes"):
            return step_notes.lines(adapter, feature)
    except Exception:
        return []


def context(cfg: Config, feature: str, judge: bool = False) -> str:
    path = cfg.feature_out(feature) / step_notes.FILE
    rel = path.relative_to(cfg.root).as_posix()
    text = NOTES.format(path=rel) if path.is_file() else ""
    return text + (decision_facts.judge_task(cfg, feature) if judge else "")
