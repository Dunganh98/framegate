from __future__ import annotations

import pathlib

from framegate.replay import run, score
from framegate.replay.candidates import Candidate
from framegate.replay.sandbox import Layout, write_json

ROW = {"name": "a", "engine_usd": 1.0, "chat_usd": 2.0, "final_rounds": 1, "redos": 0}


def test_a_fact_given_as_an_objection_counts_as_a_correction_not_as_asked(
    tmp_path: pathlib.Path,
) -> None:
    (tmp_path / "facts.md").write_text("- F1 [a]: one\n- F2 [b]: two\n- F3 [c]: three\n", "utf-8")
    write_json(tmp_path / "facts_used.json", ["F1", "F3"])

    before = score.facts(tmp_path)
    write_json(tmp_path / "facts_corrected.json", ["F3", "F2", "F9"])
    card = score.facts(tmp_path)

    assert before == {"facts": 3, "facts_used": ["F1", "F3"], "corrections": None}
    assert score._details({**ROW, **before})[5:7] == ["2/3", "-"]
    # an objection the driver left out of facts_used.json is a fact given all the same
    assert card == {"facts": 3, "facts_used": ["F1", "F2", "F3"], "corrections": 2}
    assert score._details({**ROW, **card})[5:7] == ["1/3", "2"]
    assert score.DETAILS[5:7] == ("Facts asked", "Corrections")


def test_no_objection_is_a_zero_and_no_facts_a_dash(tmp_path: pathlib.Path) -> None:
    write_json(tmp_path / "facts_corrected.json", [])
    none = score.facts(tmp_path)
    (tmp_path / "facts.md").write_text("- F1 [a]: one\n", "utf-8")

    assert none == {"facts": None, "facts_used": None, "corrections": None}
    assert score.facts(tmp_path) == {"facts": 1, "facts_used": [], "corrections": 0}
    assert score._details({**ROW, **score.facts(tmp_path)})[5:7] == ["0/1", "0"]


def test_the_results_explain_the_corrections_column(tmp_path: pathlib.Path) -> None:
    score.write_results(tmp_path, [])

    text = (tmp_path / "results.md").read_text("utf-8")
    assert "| Facts asked | Corrections | Spec questions |" in text
    assert "Corrections = facts the driver gave as an objection to a summary, not on a" in text


def test_the_driver_objects_with_a_fact_and_approves_in_a_message_of_its_own(
    tmp_path: pathlib.Path,
) -> None:
    c = Candidate("lock-free", "r", "abc1234", "bugfix")
    text = run.instructions(Layout(tmp_path, "lock-free"), c, run.Caps(10, 2), tmp_path / "repo")
    flat = " ".join(text.split())

    assert "correction F3 given for: <what the summary said, short>" in flat
    assert "to `facts_used.json` and to `facts_corrected.json`" in flat
    assert "- `facts_corrected.json`, the same way" in flat
    assert "A fact about something the summary does not mention is no objection." in flat
    assert "check it again by the same rule" in flat
    assert "send the answers alone, without `Spec OK`, and wait for the changed brief" in flat
    assert "`Spec OK` goes in a message of its own" in flat
    assert "without showing a brief, log it as a finding" in flat
    assert "At the spec brief: `Spec OK`" not in flat
