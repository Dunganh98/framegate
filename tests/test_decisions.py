from __future__ import annotations

import pathlib

import pytest

from framegate import decisions
from framegate.config import parse_config


def test_decisions_are_numbered_rows_of_the_task(tmp_path: pathlib.Path) -> None:
    cfg = parse_config(tmp_path, {})
    assert decisions.read(cfg, "f") == []

    first = decisions.add(
        cfg, "f", "default", "page size is 50", "code", "src/a.py:3", ["FT-R-001"], "implementer"
    )
    second = decisions.add(cfg, "f", "workaround", " the client retries twice ", where="Step 2")
    assert (first.id, second.id, second.text) == ("D1", "D2", "the client retries twice")
    assert decisions.read(cfg, "f") == [first, second]
    assert decisions.read(cfg, "other") == []
    assert decisions.unsourced(decisions.read(cfg, "f")) == [second]


@pytest.mark.parametrize(
    ("kind", "text", "source"),
    [("guess", "x", ""), ("default", "x", "memory"), ("default", "  ", "code")],
)
def test_a_row_with_an_unknown_kind_or_source_or_no_text_is_refused(
    tmp_path: pathlib.Path, kind: str, text: str, source: str
) -> None:
    cfg = parse_config(tmp_path, {})
    with pytest.raises(ValueError):
        decisions.add(cfg, "f", kind, text, source)
    assert decisions.read(cfg, "f") == []
