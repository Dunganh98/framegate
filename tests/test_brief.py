"""The final gate's questions: the human's answers are mapped back to the gate items."""

from __future__ import annotations

from framegate import brief
from framegate.retro import parse_answer_items

ITEMS = [
    "[parked] step 2 - neg: the sign of zero",
    "[test reviewer] Should add() accept floats?",
    "[summary agent] Should add() accept floats?",
    "[test writer] Note: the suite takes 2 min",
]


def test_answers_mapped_to_the_gate_items() -> None:
    p = brief.BriefPlan(
        questions=[(2, ITEMS[1]), (1, ITEMS[0])],
        left_out=[(3, "the same question", 2), (4, "asked with item 1", None)],
    )
    assert p.remapped
    given = parse_answer_items(
        "1. Q: Should add() accept floats?\n   A: yes\n2. Q: neg(0)\n   A: Default: 0\n"
    )
    mapped = brief.expand_answers(p, given, ITEMS)
    assert mapped.startswith(brief.MAPPED_HEADER + "\n\n1. Q: neg(0)\n   A: Default: 0\n")
    items = {it["n"]: it for it in parse_answer_items(mapped)}
    assert sorted(items) == [1, 2, 3, 4]
    assert items[2]["a"] == "yes"
    assert items[3]["a"] == "Same as item 2: yes" and items[3]["q"] == ITEMS[2]
    assert items[4]["a"] == "No answer needed (left out of the brief: asked with item 1)"


def test_a_plan_that_keeps_the_gate_numbers_needs_no_mapping() -> None:
    p = brief.BriefPlan(questions=[(1, ITEMS[0]), (2, ITEMS[1])], decided=[(None, "x")])
    assert not p.remapped


def test_sections_and_entries_of_a_brief() -> None:
    text = "# Final brief\n\n## Decisions I made\n- [4] tagged\n- bools count\n  as ints\n"
    found = brief.entries(brief.sections(text)["decisions i made"])
    assert [(e.tag, e.text) for e in found] == [(4, "tagged"), (None, "bools count\nas ints")]


def test_items_with_other_options_cannot_share_an_answer() -> None:
    items = [
        "[a] x? A: keep (default) / B: change",
        "[b] x? A: keep / B: change. No default: choose.",
        "[c] y? A: keep (default) / B: change / C: drop",
    ]
    assert brief.merge_problem(items, 1, 1) == ""
    assert brief.merge_problem(items, 2, 1) == "one has no default, the other has one"
    assert brief.merge_problem(items, 3, 1) == "their options or defaults differ"
