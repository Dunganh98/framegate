from __future__ import annotations

import pathlib

import pytest

from framegate import decision_facts, decisions
from framegate.checks import after_gate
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


NOTE = """\
## Step 1 — add
Built add().
- ASSUMPTION [FT-R-001]: bool counts as int (source: code src/a.py:3 (the old check))
- default [FT-R-001, FT-R-002]: page size is 50
- DEVIATION [none]: one query, not two (source: docs docs/api.md)
- Assumption: not tagged

## Step 2 — neg
Decisions: none

## Step 3 — fmt
Built fmt().
"""
RETRY = "## Step 1 — add\n- DEFAULT [FT-R-001, FT-R-002]: page size is 50\n- NAME [none]: Pager\n"


def test_a_step_note_becomes_rows_and_a_retry_takes_its_place(tmp_path: pathlib.Path) -> None:
    cfg = parse_config(tmp_path, {})
    assert decisions.unlogged(NOTE) == ["Step 3 — fmt"]
    assert decisions.unlogged("Assumptions: none\n") == [] and decisions.unlogged("x\n") == [""]

    decisions.take(cfg, "f", NOTE)
    rows = decisions.read(cfg, "f")
    assert [(r.id, r.kind, r.text, r.source, r.ref) for r in rows] == [
        ("D1", "assumption", "bool counts as int", "code", "src/a.py:3 (the old check)"),
        ("D2", "default", "page size is 50", "", ""),
        ("D3", "deviation", "one query, not two", "docs", "docs/api.md"),
    ]
    assert [r.spec_ids for r in rows] == [["FT-R-001"], ["FT-R-001", "FT-R-002"], []]
    assert {(r.by, r.where) for r in rows} == {("implementer", "Step 1 — add")}
    assert [(a.where, a.spec_id, a.text) for a in decisions.assumptions(cfg, "f")] == [
        ("Step 1 — add", "FT-R-001", "bool counts as int"),
        ("Step 1 — add", "FT-R-001, FT-R-002", "default: page size is 50"),
    ]

    decisions.add(cfg, "f", "error", "a reviewer's row", by="reviewer", where="Step 1 — add")
    decisions.answer(cfg, "f", "d2", " keep 50 ")
    decisions.take(cfg, "f", RETRY)
    assert [(r.id, r.kind, r.source, r.ref) for r in decisions.read(cfg, "f")] == [
        ("D2", "default", "answer", "keep 50"),
        ("D4", "error", "", ""),
        ("D5", "name", "", ""),
    ]


REVIEW = """\
## Structure findings
- src/a.py: two concepts -> split

## Decisions
- D1: no source
- d2: source: task "pages of 50"
- D3: source: code src/q.py:9
- D9: source: docs nowhere
- ERROR [FT-R-002]: an empty page raises ValueError
"""


def test_the_reviewer_judges_the_sources_and_adds_what_was_not_logged(
    tmp_path: pathlib.Path,
) -> None:
    cfg = parse_config(tmp_path, {})
    decisions.take(cfg, "f", NOTE)
    decisions.answer(cfg, "f", "D3", "one query is fine")
    for _ in range(2):
        decisions.judge(cfg, "f", REVIEW)
    rows = decisions.read(cfg, "f")
    assert [(r.id, r.source, r.ref, r.judged, r.by) for r in rows] == [
        ("D1", "", "", "reviewer", "implementer"),
        ("D2", "task", '"pages of 50"', "reviewer", "implementer"),
        ("D3", "answer", "one query is fine", "", "implementer"),
        ("D4", "", "", "", "reviewer"),
    ]
    assert (rows[3].kind, rows[3].where) == ("error", "Decisions")
    assert [(a.where, a.spec_id, a.text) for a in decisions.retro_items(cfg, "f")] == [
        ("Step 1 — add", "FT-R-001", "assumption (no source): bool counts as int"),
        ("Step 1 — add", "FT-R-001, FT-R-002", 'default (task "pages of 50"): page size is 50'),
        ("Step 1 — add", "none", "deviation (answer one query is fine): one query, not two"),
        ("Decisions", "FT-R-002", "error (no source): an empty page raises ValueError"),
    ]


def test_the_reviewer_s_task_lists_the_decisions_to_judge(tmp_path: pathlib.Path) -> None:
    cfg = parse_config(tmp_path, {})
    assert after_gate.context(cfg, "f", judge=True) == ""
    decisions.take(cfg, "f", NOTE)
    task = after_gate.context(cfg, "f", judge=True)
    assert task.startswith("\n\n" + decision_facts.JUDGE + "\n- D1 assumption [FT-R-001]: ")
    assert task.endswith("- D3 deviation [none]: one query, not two (docs docs/api.md)")
    assert after_gate.context(cfg, "f") == ""


def test_decide_lists_the_rows_and_records_an_answer(tmp_path: pathlib.Path) -> None:
    from framegate.cli import build_parser

    cfg = parse_config(tmp_path, {})
    decisions.take(cfg, "f", NOTE)
    said: list[str] = []
    parse = build_parser().parse_args
    assert decisions.run(cfg, parse(["decide", "f"]), said.append) == 0
    assert said[0] == "3 decision(s) of f, 1 without a source."
    assert said[2] == "- D2 default [FT-R-001, FT-R-002]: page size is 50 (no source)"
    assert decisions.run(cfg, parse(["decide", "f", "D2", "keep", "50"]), said.append) == 0
    assert said[-1] == "- D2 default [FT-R-001, FT-R-002]: page size is 50 (answer keep 50)"
    assert decisions.run(cfg, parse(["decide", "f", "D9", "x"]), said.append) == 1
    assert decisions.run(cfg, parse(["decide", "f", "D1"]), said.append) == 1
    assert len(decisions.unsourced(decisions.read(cfg, "f"))) == 0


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


def test_a_source_is_read_with_a_comma_after_it_and_a_full_stop_behind(
    tmp_path: pathlib.Path,
) -> None:
    note = (
        '## Decisions\n- NAME [FT-R-001]: an empty text too (source: task, FT-I-001 "non-empty").\n'
    )
    assert decisions.unlogged("## Step 1\n- Decisions: none\n") == []
    assert [(r.text, r.source, r.ref) for r in decisions.parse(note)] == [
        ("an empty text too", "task", 'FT-I-001 "non-empty"')
    ]


def test_a_decision_without_a_source_is_a_final_gate_item_once(tmp_path: pathlib.Path) -> None:
    from framegate.orchestrator import ALWAYS_ASKED

    cfg = parse_config(tmp_path, {})
    cfg.feature_out("f").mkdir(parents=True)
    decisions.add(cfg, "f", "default", "page size is 50", "code", "src/a.py:3", ["FT-R-001"])
    decisions.add(cfg, "f", "name", "the key is `age`.", spec_ids=["FT-R-002"], by="implementer")
    decisions.add(cfg, "f", "format", "dates are ISO")
    found = decisions.ask(cfg, "f", [], frozenset({"D3"}))
    assert found == [
        "[decision] D2 (name, FT-R-002, logged by the implementer): the key is `age`. Nothing "
        "states this: no spec file, no code and no doc. A: keep it as built (default) / B: "
        "change it: write what it should be."
    ]
    path = cfg.feature_out("f") / "open_questions.md"
    assert path.read_text(encoding="utf-8") == f"- {found[0]}\n"
    assert decisions.ask(cfg, "f", found, frozenset({"D3"})) == []
    assert decisions.WHO in ALWAYS_ASKED
