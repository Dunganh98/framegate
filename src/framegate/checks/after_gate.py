from __future__ import annotations

import contextlib
from collections.abc import Callable, Sequence

from framegate import graph
from framegate.adapters.base import LanguageAdapter
from framegate.checks import step_notes

Waiting = Callable[[str], contextlib.AbstractContextManager[None]]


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
        graph.write(adapter, feature)
    if scope != "step" or not steps or not green:
        return []
    try:
        with waiting("step notes"):
            return step_notes.lines(adapter, feature)
    except Exception:
        return []
