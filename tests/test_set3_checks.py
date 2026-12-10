from __future__ import annotations

import pathlib

from conftest import DemoRepo, git, init_git
from framegate import doc_proposals, state
from framegate.checks import plan_rewords, spec_lint, spec_rows, spec_text
from framegate.config import load_config
from framegate.orchestrator import package_text
from framegate.replay import run
from framegate.replay.candidates import Candidate
from framegate.replay.sandbox import Layout
from framegate.retro import build
from test_checks import adapter_for, write

HEAD = "| Member | Parameter | Valid domain | Outside the domain (null, undefined enum) | Copy |"
ROWS = [
    "| `build` | `risk` | `None` or a result | an unknown status is an error; "
    "an `ok` result with a `None` field is undefined and untested | new dict |",
    "| `Field` | `flag` | `bool` | not validated (undefined; "
    "cannot occur: every caller passes a literal) | n/a |",
    '| `build` | `name` | a str | `"undefined"` is a legal name | n/a |',
]
DOMAIN = "\n".join(
    ["# Design", "", "## Input domain and copy semantics", HEAD, "|---|---|---|---|---|", *ROWS, ""]
)


def test_an_input_the_design_leaves_open_must_say_why_it_cannot_occur(
    demo_repo: DemoRepo,
) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    (r.root / "specs/demo/design.md").write_text(DOMAIN, encoding="utf-8")
    found = spec_rows.undefined_input_problems(cfg, "demo")
    assert len(found) == 1 and set(found) <= set(spec_lint.problems(cfg, "demo")), found
    assert found[0].startswith(
        "design.md, Input domain and copy semantics, build.risk: "
        '"an `ok` result with a `None` field is undefined and untested" leaves an input open'
    )
    assert found[0].endswith("it is a question to the user first")
    for mode in ("_template", "_template_bugfix", "_template_refactor"):
        text = package_text("templates", "specs", mode, "design.md")
        (r.root / "specs/demo/design.md").write_text(text, encoding="utf-8")
        assert spec_rows.undefined_input_problems(cfg, "demo") == []


def test_a_structure_fix_without_a_commit_reads_not_applied_in_the_retro() -> None:
    events = [
        {"kind": "structure_findings", "findings": ["src/a.py: two copies of one value."]},
        {"kind": "agent_run", "step": "structure fixes", "seconds": 60, "cost": 0.1},
        {"kind": "gate", "step": "structure fixes", "passed": True, "seconds": 30},
        {"kind": "structure_not_applied", "findings": [], "commits": []},
    ]
    assert "Fix: not applied, nothing committed, together with" in build("f", events).text


def test_the_driver_calls_the_chat_as_a_command_of_the_replay(tmp_path: pathlib.Path) -> None:
    lay = Layout(tmp_path, "lock-free")
    c = Candidate("lock-free", "r", "abc1234", "bugfix")
    text = run.instructions(lay, c, run.Caps(10, 2), tmp_path / "repo")
    project = (pathlib.Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    assert 'framegate-replay-chat = "framegate.replay.chat:main"' in project
    assert "framegate-replay-chat --wait" in text and "python -m framegate" not in text


def test_a_run_proposal_takes_the_spec_answer_for_the_same_place(demo_repo: DemoRepo) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    spec = r.root / "specs/demo/requirements.md"
    said = (
        "- docs/design.md, the `lock` row of the §7 table (about line 456): today: old -> "
        "proposed: new (why) [answered: later]\n"
        "- docs/arch.md, Kafka message section: add the three new names [answered: apply]\n"
    )
    old = spec.read_text(encoding="utf-8")
    spec.write_text(f"{old}\n## Proposed doc updates\n{said}", encoding="utf-8")
    run = r.root / doc_proposals.run_file(cfg, "demo")
    run.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "- docs/design.md, §7 table, `lock` row (line 456): today: old -> code now: epoch",
        "- docs/design.md, §7 exit codes: today: a -> proposed: b (new)",
        "- docs/design.md, §9 flags: today: a -> proposed: c (new)",
        "- docs/arch.md, Kafka message section: today: no names -> proposed: the names (spec)",
    ]
    run.write_text("\n".join(lines) + "\n", encoding="utf-8")
    found = {
        p.text[2:28]: p.answer for p in doc_proposals.proposals(cfg, "demo") if p.origin == "run"
    }
    assert found == {
        "cs/design.md, §7 table, `l": "later",
        "cs/design.md, §7 exit code": "later",
        "cs/design.md, §9 flags: to": "",
        "cs/arch.md, Kafka message ": "apply",
    }


WORKFLOW = """\
X = 1
# Phase 5's composite message can carry
# every analytic at once.
Y = 2
# Composite message of the loop.
Z = 3
"""
REWORD = (
    "## Step 1: wire\n"
    'Reword: `src/pkg/w.py:5` (names two parts) and the comment above ("composite message can '
    'carry every analytic at once", "Composite message of the loop").\n'
)


def test_a_quoted_text_of_a_reword_line_names_its_lines(tmp_path: pathlib.Path) -> None:
    assert plan_rewords.phrases(REWORD)[0][0] == "src/pkg/w.py"
    assert plan_rewords.located(WORKFLOW, "composite message can carry every analytic at once") == (
        2,
        3,
    )
    assert plan_rewords.located("a b c d\n# a b c d\n", "a b c d") is None  # twice: not told apart
    init_git(tmp_path)
    write(tmp_path, "specs/f/plan.md", "# Plan\n\n" + REWORD)
    write(tmp_path, "src/pkg/w.py", WORKFLOW)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "spec")
    a = adapter_for(tmp_path, {"protected": {"paths": []}})
    state.set_marker(a.cfg, "spec-approved/f")
    write(tmp_path, "src/pkg/w.py", WORKFLOW.replace("of the loop", "of the hourly loop"))
    res = plan_rewords.check(a, "f", [1])
    assert res.status == "FAIL" and res.summary == "1/2 range(s) touched"  # line 5 holds its text
    assert "REWORD NOT DONE: src/pkg/w.py:2-3 (plan step 1): the lines are" in res.output
    write(
        tmp_path, "src/pkg/w.py", WORKFLOW.replace("every analytic", "all").replace("of the", "of")
    )
    assert plan_rewords.check(a, "f", [1]).status == "PASS"


def test_a_doc_line_that_proposes_no_text_is_refused_at_the_spec_check(
    demo_repo: DemoRepo,
) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    spec = r.root / "specs/demo/requirements.md"
    old = spec.read_text(encoding="utf-8")
    lines = (
        "- docs/tasks.md and docs/guide/: the owner's files; this task proposes nothing.\n"
        "- docs/design.md, Calc: today: 'any number' -> proposed: 'ints only' (built)\n"
        "- docs/guide.md, Input: today: 'floats' -> code now: refused [answered: later]\n"
        "- README.md: add() takes two ints\n"
    )
    spec.write_text(f"{old}\n## Proposed doc updates\n{lines}\n## Non-goals\n- none\n", "utf-8")
    found = spec_text.doc_line_problems(cfg, "demo")
    assert len(found) == 1 and set(found) <= set(spec_lint.problems(cfg, "demo")), found
    assert found[0].startswith(
        "requirements.md, Proposed doc updates: \"docs/tasks.md and docs/guide/: the owner's files"
    )
    assert (
        "proposes no text" in found[0] and 'gets no line ("None." when no doc changes)' in found[0]
    )
