"""retro_input.md: item IDs per question / failed attempt / escalation / rejection / review
finding / final-gate failure, and the coverage check of retro_proposals.md."""

from __future__ import annotations

import json
import pathlib

import pytest

from conftest import DemoRepo, git, init_git
from framegate.config import load_config
from framegate.gates import GateReport, gate_report
from framegate.orchestrator import package_text
from framegate.retro import (
    add_knowledge,
    archive_rounds,
    build,
    knowledge_items,
    match_answer,
    missing_ids,
    parse_answer_items,
    split_questions,
    ungeneral_changes,
)
from framegate.state import feature_finished
from test_checks import adapter_for, write


def test_answers_matched_per_question() -> None:
    """Each question gets its own numbered answer (seen live: every question showed the same
    cut slice of answers.md). Items match on the question text, either way round clipped."""
    answers = (
        "# Answers (final gate)\n\n"
        "1. Q: step 2 - record: no reasonable assumption possible\n"
        "   A: Re-scan for seeds where a duel lap runs out.\n"
        "      Pin them; one extra match each.\n"
        "2. Q: [test writer] MAR-R-003 vs MAR-E-009: a duel where he picks Jockey and the lap "
        "runs out ...\n"
        "   A: A Missed entry, yes.\n"
        "3. No floats.\n"
    )
    items = parse_answer_items(answers)
    assert [(i["n"], i["a"]) for i in items] == [
        (1, "Re-scan for seeds where a duel lap runs out.\nPin them; one extra match each."),
        (2, "A Missed entry, yes."),
        (3, "No floats."),
    ]
    q = "MAR-R-003 vs MAR-E-009: a duel where he picks Jockey and the lap runs out, then what?"
    assert match_answer(q, items) == "A Missed entry, yes."
    assert match_answer("Something else entirely?", items) is None
    events = [
        {"kind": "spec_approved"},
        {"kind": "questions", "phase": "TESTS", "who": "test writer", "questions": f"- {q}\n- Y?"},
        {"kind": "answer", "gate": "final", "answer": answers, "items": items},
    ]
    text = build("f", events).text
    assert "Answer:\n~~~\nA Missed entry, yes.\n~~~" in text
    assert "Question: Y?\nAnswer:\n~~~\n(not answered: no numbered answer" in text
    assert "Re-scan" not in text


def test_knowledge_items_and_adding_them() -> None:
    proposals = (
        "# Retro\n\n## 1. Something\n- K9 [Tools]: not in the section\n\n"
        "## Project knowledge\n- K1 [Never changes]: the fingerprint hashes the whole report\n"
        "- K2 [Seeds]: find seeds with `scan`\n\nNot acted on: none\n"
    )
    assert knowledge_items(proposals) == [
        (1, "Never changes", "the fingerprint hashes the whole report"),
        (2, "Seeds", "find seeds with `scan`"),
    ]
    base = "# Project knowledge\n\n## Never changes\n<!-- c -->\n- old fact\n\n## Tools\n"
    text = add_knowledge(base, "never changes", "- new fact")
    assert text == (
        "# Project knowledge\n\n## Never changes\n<!-- c -->\n- old fact\n- new fact\n\n## Tools\n"
    )
    assert add_knowledge(base, "Seeds", "- x").endswith("## Tools\n\n## Seeds\n- x\n")


def test_split_questions() -> None:
    text = "# Questions\n- First?\n  more detail\n* Second?\n1. Third?\n2) Fourth?\n"
    assert split_questions(text) == ["First?\nmore detail", "Second?", "Third?", "Fourth?"]
    assert split_questions("Just one question without bullets?") == [
        "Just one question without bullets?"
    ]
    assert split_questions("  \n") == []


def test_missing_ids() -> None:
    proposals = "Evidence: Q10, F1.\n- E1: one-off\n"
    assert missing_ids(proposals, ["Q1", "Q10", "F1", "E1", "G1"]) == ["Q1", "G1"]
    assert missing_ids("", []) == []


def test_build_all_kinds() -> None:
    events = [
        {"kind": "questions", "phase": "TESTS", "step": None, "questions": "- A?\n- B?\n"},
        {"kind": "answer", "waiting": "questions", "aborted": False, "answer": "A: yes. B: no."},
        {"kind": "questions", "phase": "IMPLEMENT", "step": "step 2 - x", "questions": "C?"},
        {"kind": "answer", "waiting": "questions", "aborted": True, "answer": ""},
        {"kind": "questions", "phase": "REVIEW", "questions": "D?"},  # never answered
        {"kind": "gate", "phase": "IMPLEMENT", "step": "s1", "attempt": 1, "passed": False},
        {"kind": "gate", "phase": "IMPLEMENT", "step": "s1", "attempt": 2, "passed": True},
        {"kind": "escalation", "phase": "IMPLEMENT", "step": "s1", "attempts": 3, "failed": ["x"]},
        {"kind": "human_gate", "gate": "tests", "approved": False, "reason": "too weak"},
        {"kind": "human_gate", "gate": "tests", "approved": True, "reason": None},
        {"kind": "review_findings", "tests": ["t::a", "t::b"]},
        {"kind": "human_gate", "gate": "review", "approved": False, "reason": "invalid"},
        {"kind": "final_gates", "passed": False, "failed": ["mutation score"], "excerpt": "low"},
        {"kind": "agent_run", "phase": "SUMMARY"},
        {
            "kind": "permission_denials",
            "phase": "IMPLEMENT",
            "step": "s1",
            "denials": [{"tool": "PowerShell", "input": "cd src; dotnet test"}],
        },
    ]
    ri = build("f", events, review_notes="notes")
    assert ri.ids == [
        "Q1",
        "Q2",
        "Q3",
        "Q4",
        "F1",
        "E1",
        "R1",
        "V1",
        "V2",
        "R2",
        "G1",
        "D1",
    ]  # event order
    assert ri.counts == {
        "Q": 4,
        "F": 1,
        "E": 1,
        "R": 2,
        "V": 2,
        "S": 0,
        "G": 1,
        "D": 1,
        "A": 0,
        "P": 0,
    }
    t = ri.text
    assert "questions 4 (3 rounds); failed attempts 1; escalations 1; human rejections 2" in t
    assert "### Q1 — TESTS\nQuestion: A?" in t and "A: yes. B: no." in t
    assert "### Q3 — IMPLEMENT / step 2 - x" in t and "aborted: the spec had to change" in t
    assert "### Q4 — REVIEW\nQuestion: D?\nAnswer:\n~~~\n(not answered: the tests gate" in t
    assert "Failing checks: (not recorded)" in t  # old events without `failed`
    assert "### E1 — IMPLEMENT / s1 failed 3 attempts" in t and "(not resolved yet)" in t
    assert "### R1 — tests gate rejected\nReason: too weak" in t
    assert "### R2 — review gate rejected" in t
    assert "### V1 — t::a\nHuman decision: rejected (no fix): invalid" in t
    assert "### G1 — final gates failed: mutation score" in t and "low" in t
    assert "## Review notes" in t
    assert "final gate failures 1; permission denials 1" in t
    assert "### D1 — IMPLEMENT / s1: PowerShell denied\nDenied call:\n~~~\ncd src; dotnet test" in t
    assert missing_ids("- D1: wrong form", ["D1"]) == []


def test_summarize_denials() -> None:
    from framegate.tool_calls import summarize_denials

    raw = [
        {
            "tool_name": "Bash",
            "tool_use_id": "x",
            "tool_input": {"command": "ls", "description": "d"},
        },
        {"tool_name": "Write", "tool_input": {"file_path": "tests/a.py", "content": "..."}},
        {"tool_name": "WebFetch", "tool_input": {"prompt": "p" * 400}},
        "junk",
    ]
    out = summarize_denials(raw)
    assert out[0] == {"tool": "Bash", "input": "ls"}
    assert out[1] == {"tool": "Write", "input": "tests/a.py"}
    assert out[2]["input"].startswith('{"prompt": "ppp') and out[2]["input"].endswith("...")
    assert len(out) == 3 and summarize_denials(None) == []


def test_gate_report_details(tmp_path: pathlib.Path) -> None:
    framed = tmp_path
    init_git(framed)
    write(framed, ".gitignore", "out/\n.phase\n")
    write(framed, "src/pkg/a.py", "X = 1\n")
    write(framed, "tests/test_a.py", "def test_a() -> None:\n    assert True\n")
    git(framed, "add", "-A")
    git(framed, "commit", "-q", "-m", "base")
    git(framed, "tag", "tests-approved/f")
    write(framed, "tests/test_a.py", "def test_a() -> None:\n    assert False\n")
    a = adapter_for(framed, {"gates": {"commands": {"lint": [], "format": [], "typecheck": []}}})
    rep = gate_report(a, "f", "step")
    assert not rep.ok and rep.failed == ["frame diff", "tests (current + earlier steps)"]
    excerpt = rep.excerpt()
    assert excerpt.startswith("[FAIL] frame diff") and "[FAIL] tests (current" in excerpt
    long = GateReport(False, "", ["x"], [], {"x": "\n".join("y" * 300 for _ in range(12))})
    assert long.excerpt().startswith("...") and len(long.excerpt()) == 2003


def test_parse_result_stream_counts_api_turns() -> None:
    """stream-json (claude 2.1.321): one line per content block, blocks of one API turn share
    the message id. --max-turns caps these turns; num_turns counts prompt + tool results."""
    from framegate.orchestrator import hit_cap, parse_result

    lines = [
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"id": "m1", "content": [{"type": "tool_use"}]}},
        {"type": "assistant", "message": {"id": "m1", "content": [{"type": "tool_use"}]}},
        {"type": "assistant", "message": {"id": "m1", "content": [{"type": "tool_use"}]}},
        {"type": "user", "message": {"content": []}},
        {"type": "rate_limit_event"},
        {"type": "assistant", "message": {"id": "m2", "content": [{"type": "tool_use"}]}},
        {
            "type": "result",
            "subtype": "error_max_budget_usd",
            "terminal_reason": "budget_exhausted",
            "is_error": True,
            "num_turns": 5,
            "total_cost_usd": 0.0045,
        },
    ]
    import json

    res = parse_result("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
    assert res["api_turns"] == 2 and res["num_turns"] == 5
    assert hit_cap(res) == "budget"
    assert hit_cap({"subtype": "error_max_turns"}) == "turns"
    assert hit_cap({"subtype": "success", "terminal_reason": "completed"}) is None
    # a single JSON object (--output-format json) still works; no stream -> api_turns None
    one = parse_result(json.dumps({"type": "result", "num_turns": 46, "subtype": "success"}))
    assert one["api_turns"] is None and one["num_turns"] == 46
    bad = parse_result("", "Error: boom")
    assert bad["is_error"] and bad["result"] == "Error: boom"


def test_rephrased_answers_match_on_spec_ids_and_words() -> None:
    """Seen live (a C# feature): the final gate's `Q:` lines reworded all four test-writer
    questions, so none matched on the first words and the retro said "not answered"."""
    asked = (
        "- ORD-R-010: `OtherRate` = fill rate of the other order type at his own timing. "
        "The test assumes the rush factor (SdY x 1.15) with the same queue, clerk and Timing "
        "(design.md: `OrderSituationFor(h, aimY, ErrorScale(Timing), !rush)`). Confirm.\n"
        "- ORD-R-008 / ORD-R-012: the tests pass the review's `AimZ` to the span functions. "
        "Confirm that the span functions clamp their own aimZ the same way.\n"
        "- ORD-E-009 (express): an empty waited span needs a synthetic clerk with "
        "`ClerkSkill = -0.2`; confirm that a synthetic out-of-range `ClerkSkill` is acceptable.\n"
    )
    answers = (
        "1. Q: step 1 - calculators: two frozen tests contradict ORD-R-005.\n   A: Fix the tests.\n"
        "2. Q: [test writer] ORD-R-010: `OtherRate` SdY via the rush factor with the same queue, "
        "clerk and Timing (`OrderSituationFor(h, aimY, ErrorScale(Timing), !rush)`). "
        "Confirm.\n   A: Confirmed.\n"
        "3. Q: [test writer] ORD-R-008 / ORD-R-012: confirm that the span functions clamp their "
        "own aimZ with `ClampAimZ`.\n   A: Yes, they clamp.\n"
        "4. Q: [test writer] ORD-E-009 (express): a synthetic clerk with `ClerkSkill = -0.2` for "
        "an empty waited span. Acceptable?\n   A: Yes, fine.\n"
    )
    items = parse_answer_items(answers)
    events = [
        {"kind": "questions", "phase": "TESTS", "who": "test writer", "questions": asked},
        {"kind": "answer", "gate": "final", "answer": answers, "items": items},
    ]
    text = build("f", events).text
    for reply in ("Confirmed.", "Yes, they clamp.", "Yes, fine."):
        assert f"Answer:\n~~~\n{reply}\n~~~" in text
    assert "not answered" not in text and "Fix the tests" not in text
    # two items equally close: no guess
    twins = [
        {"n": 1, "q": "ORD-R-010 rush factor?", "a": "x"},
        {"n": 2, "q": "ORD-R-010 rush factor?", "a": "y"},
    ]
    assert match_answer("ORD-R-010: the rush factor, confirm?", twins) is None


def test_answers_looked_up_in_every_round_and_the_archive() -> None:
    """A question answered in a later round (or only findable through questions_archive.md, where
    plain numbered answers get the question shown at that number) is still paired; with answer
    rounds and a spec update but no match, the retro says the lookup failed, not that nobody
    answered."""
    events = [
        {"kind": "questions", "phase": "TESTS", "questions": "- Do seeds 3 and 7 hold a duel?\n"},
        {"kind": "answer", "gate": "final", "answer": "1. Q: step 1 - x\n   A: Redo it.\n"},
        {"kind": "spec_update", "gate": "final", "ref": "ANS-1"},
        {
            "kind": "answer",
            "gate": "final",
            "answer": "1. Q: Do seeds 3 and 7 hold a duel?\n   A: Yes.\n",
        },
    ]
    assert "Answer:\n~~~\nYes.\n~~~" in build("f", events).text
    archive = (
        "<!-- final gate: parked -->\n- [step 1 - x] Which rule wins?\n- Do seeds 3 and 7 hold a "
        "duel?\n\n### Answer ANS-1 (answers.md)\n# Answers (final gate)\n\n1. The first rule.\n"
        "2. Seeds 3 and 7 do.\n\n---\n<!-- final gate: parked -->\n- [step 2] y\n\n"
        "### Answer ANS-2 (answers.md)\n1. Q: step 2\n   A: z\n"
    )
    rounds = archive_rounds(archive)
    assert [[(i["q"], i["a"]) for i in r] for r in rounds] == [
        [
            ("[step 1 - x] Which rule wins?", "The first rule."),
            ("Do seeds 3 and 7 hold a duel?", "Seeds 3 and 7 do."),
        ],
        [("step 2", "z")],
    ]
    plain = [
        events[0],
        {"kind": "answer", "gate": "final", "answer": "1. The first rule.\n2. Seeds 3 and 7 do.\n"},
        {"kind": "spec_update", "gate": "final", "ref": "ANS-1"},
    ]
    assert "Answer:\n~~~\nSeeds 3 and 7 do.\n~~~" in build("f", plain, archive=archive).text
    failed = build("f", plain).text
    assert "(answer lookup failed: 1 answer round(s) and a spec update followed" in failed
    assert "(not answered" not in failed


def test_structure_findings_are_items_with_the_cost_of_their_fix() -> None:
    """Live (a refactor): the reviewer found a method over the spec's limit; the fix took
    a quarter of the run, and the retro did not see it."""
    long = "src/a.cs: `Plan` is 73 lines, the target is 70. -> Move the closing block out."
    events = [
        {"kind": "structure_findings", "findings": [long, "src/b.cs: no doc comment."]},
        {"kind": "agent_run", "step": "structure fixes", "seconds": 405, "cost": 0.17},
        {"kind": "gate", "step": "structure fixes", "passed": False, "seconds": 30},
        {"kind": "agent_run", "step": "structure fixes", "seconds": 60, "cost": 0.1},
        {"kind": "gate", "step": "structure fixes", "passed": True, "seconds": 231},
        {"kind": "structure_fixed", "findings": [long]},
        {"kind": "gate", "step": "structure fixes", "passed": True, "seconds": 999},  # later
    ]
    ri = build("f", events)
    assert ri.ids == ["S1", "S2", "F1"] and ri.counts["S"] == 2  # the failed gate: F1
    assert "review findings 0; structure findings 2; final gate failures 0" in ri.text
    assert (
        "### S1 \u2014 src/a.cs: `Plan` is 73 lines, the target is 70. -> Move the closing bl..."
        in (ri.text)
    )
    fix = (
        "Fix: done, together with the other findings of this review: 2 implementer run(s) "
        "(465 s, $0.27), 2 gate run(s) (261 s, 1 failed)"
    )
    assert ri.text.count(fix) == 2
    assert missing_ids("S1 cost a fix run", ri.ids) == ["S2", "F1"]
    open_ = build("f", events[:1])
    assert "Fix: (not started)" in open_.text
    dropped = build("f", [*events[:5], {"kind": "structure_not_applied", "findings": [long]}])
    assert "Fix: not applied, nothing committed, together with the other" in dropped.text


def test_the_chat_notes_reach_the_retro_as_a_bounded_digest() -> None:
    notes = [{"kind": "chat_note", "ts": "2026-11-17T10:00:00", "text": f"n{i}"} for i in range(42)]
    ri = build("f", notes)
    chat = ri.text.split("## Chat")[1].splitlines()[2:]
    assert chat[0] == "(2 earlier note(s) left out)" and len(chat) == 41
    assert chat[1] == "- 2026-11-17T10:00 n2" and ri.ids == []
    assert "## Chat" not in build("f", []).text


def test_retro_of_a_run_that_stopped_before_done(
    demo_repo: DemoRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    r = demo_repo
    assert r.af("retro", "demo") == 1  # no spec OK yet
    assert r.af("approve-spec", "demo") == 0
    assert r.af("note", "demo", "asked: keep the old API?", "->", "user: " + "no " * 200) == 0
    progress = r.root / "out" / "demo" / "progress.json"
    stopped = {"phase": "IMPLEMENT", "feedback": "fix the test", "attempt": 2}
    stopped["interrupted"] = {"phase": "IMPLEMENT", "how": "Ctrl+C"}
    progress.write_text(json.dumps(stopped), encoding="utf-8")
    assert r.af("retro", "demo") == 0
    assert {k: r.progress()[k] for k in stopped} == stopped
    assert not feature_finished(load_config(r.root), "demo")
    assert (r.root / "out/demo/retro_proposals.md").is_file()
    ri = (r.root / "out/demo/retro_input.md").read_text(encoding="utf-8")
    assert "## Run state: stopped before DONE" in ri
    assert "The run reached IMPLEMENT of " in ri and ": interrupted (Ctrl+C). " in ri
    [note] = [x for x in ri.splitlines() if "asked: keep the old API? -> user: no no" in x]
    assert len(note) < 330
    # past the final gate the run does the retro
    progress.write_text(json.dumps({"phase": "DONE"}), encoding="utf-8")
    capsys.readouterr()
    assert r.af("retro", "demo") == 1
    assert "passed the final gate" in capsys.readouterr().err


def test_a_template_or_role_change_needs_a_general_rule() -> None:
    fence = "`" * 3
    template = f"{fence}diff\n--- specs/_template/requirements.md\n+<!-- a line -->\n{fence}\n"
    role = "~~~diff\n framegate/roles/tests.md:\n+- a line\n~~~\n"
    check = f"{fence}python\n# framegate/checks/x.py reads specs/_template/plan.md\n{fence}\n"
    text = (
        "## Brief\n1. a -> a template line in specs/_template/ (recommend: take)\n\n"
        f"## 1. A gap\nFix:\n{template}Scope: framework\n\n"
        f"## 2. Another\n{role}\n"
        f"## 3. With the rule\n{template}General rule: every refusal names its source.\n\n"
        f"## 4. A check\nThe template has it (specs/_template/plan.md:12).\n{check}"
    )
    assert ungeneral_changes(text) == ["1. A gap", "2. Another"]
    assert ungeneral_changes("") == []
    role_text = package_text("roles", "retro.md")
    assert "General rule: <one sentence that holds for any project>" in role_text
    assert "Propose a spec-template change" not in role_text
