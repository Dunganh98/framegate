from __future__ import annotations

import json

import pytest

from conftest import DemoRepo
from framegate import knowledge, project_knowledge, said, seen, spec_questions
from framegate.checks import spec_claims, spec_lint
from framegate.config import load_config
from framegate.hooks import protect_paths
from framegate.orchestrator import package_text

SRC = "Source"
DESIGN = f"""\
# Demo — Design

## Public interfaces
| New / changed member | Shape from |
|---|---|
| `add(a, b)` | task: "add two  ints" |
| `total(values)` | task: "sum a list" |
| `mean(values)` | task |
| none | task |

## Error handling
| Situation | Exception / result | Spec ID | {SRC} |
|---|---|---|---|
| a str | `TypeError("ints only")` | DEMO-E-001 | code: src/demo/__init__.py:add |
| a float | `TypeError` | DEMO-E-001 | code: __init__.py:subtract |
| a list | `TypeError` | DEMO-E-001 | code: src/demo/__init__.py: "One function" |
| a dict | `TypeError` | DEMO-E-001 | code: src/demo/gone.py:add |
| a set | `TypeError` | DEMO-E-001 | code: `add` |
| None | `ValueError("no value")` | DEMO-E-001 | docs: docs/api.md |
| a bool | counted as an int | DEMO-E-001 | docs: docs/api.md "bools are ints" |
| a tuple | `KeyError` | DEMO-E-001 | docs: docs/api.md |
| bytes | refused | DEMO-E-001 | knowledge: P1 |
| a date | refused | DEMO-E-001 | knowledge: P7 |
| a path | refused | DEMO-E-001 | asked: S20 |
| a set of sets | refused | DEMO-E-001 | as usual |

## Command-line surface
| Option | Default | Spec ID |
|---|---|---|
| `--round` | 2 | DEMO-R-001 |
"""
REQUIREMENTS = """\
# Demo — Requirements

Feature code: DEMO

## Requirements
| ID | Requirement | Acceptance criterion |
|---|---|---|
| DEMO-R-001 | add() returns the sum of two ints | given 2, 3 when add then 5 |

## Edge cases
| ID | Situation | Expected behavior | Source |
|---|---|---|---|
| DEMO-E-001 | a non-int argument | raises TypeError matching "ints only" | task: "ints only" |
| DEMO-E-002 | | | |

## Test data and fixtures
- `tests/test_demo.py::TestAdd::test_sum` (changed; source: task: "add two ints")
- `tests/test_demo.py::TestAdd::test_float`
- `tests/test_demo.py::TestAdd::test_str` (unchanged)
"""
TASK = (
    "Please add two ints, total(values) and mean(values) too.\n"
    'Anything else is refused with "ints only".\n'
)


@pytest.fixture
def repo(demo_repo: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> DemoRepo:
    monkeypatch.delenv(seen.CHAT_ENV, raising=False)
    monkeypatch.delenv("FRAMEGATE_AGENT", raising=False)
    spec = demo_repo.root / "specs" / "demo"
    (spec / "design.md").write_text(DESIGN, encoding="utf-8")
    (spec / "requirements.md").write_text(REQUIREMENTS, encoding="utf-8")
    (spec / said.TASK).write_text(TASK, encoding="utf-8")
    (demo_repo.root / "docs").mkdir(exist_ok=True)
    (demo_repo.root / "docs" / "api.md").write_text(
        "A missing value: `ValueError('no value')`... ValueError(\"no value\"); bools are ints.\n",
        encoding="utf-8",
    )
    return demo_repo


def whys(repo: DemoRepo) -> dict[str, str]:
    found = spec_claims.claims(load_config(repo.root), "demo")
    return {c.where.split(", ", 2)[-1]: c.why for c in found}


def test_every_source_is_looked_up(repo: DemoRepo) -> None:
    cfg = load_config(repo.root)
    record = knowledge.Record(knowledge.REPO, [], "tests", "fixtures are generated", "task")
    project_knowledge.add(cfg, [record])

    assert whys(repo) == {
        "add(a, b)": "",
        "total(values)": 'specs/demo/task.md does not hold "sum a list"',
        "mean(values)": 'it quotes none of the task\'s words (`task: "<words>"`)',
        "a str": "",
        "a float": "src/demo/__init__.py has no `subtract`",
        "a list": "",
        "a dict": "src/demo/gone.py is no file of the repository",
        "a set": "it names no file (`code: <file>:<symbol>`)",
        "None": "",
        "a bool": "",
        "a tuple": "docs/api.md holds no value of the row",
        "bytes": "",
        "a date": "no project knowledge record P7",
        "a path": "no answer S20 is recorded",
        "a set of sets": "no source",
        "--round": "no source given",
        "DEMO-E-001": "",
        "tests/test_demo.py::TestAdd::test_sum": "",
        "tests/test_demo.py::TestAdd::test_float": "no source given",
    }


def test_without_a_task_text_no_task_source_holds(repo: DemoRepo) -> None:
    (repo.root / "specs" / "demo" / said.TASK).unlink()
    assert whys(repo)["add(a, b)"] == (
        "no task text is kept (specs/demo/task.md: the user's messages)"
    )


def test_a_bug_fix_written_as_prose_is_one_decision(repo: DemoRepo) -> None:
    design = repo.root / "specs" / "demo" / "design.md"
    design.write_text("# Bug\n\n## Fix\nClamp the value\nto zero.\n", encoding="utf-8")
    assert whys(repo)["Fix"] == "no source given"
    design.write_text(
        "# Bug\n\n## Fix\nClamp.\n\n| Design choice | Source |\n|---|---|\n"
        '| clamps to 0 | task: "ints only" |\n',
        encoding="utf-8",
    )
    assert whys(repo)["clamps to 0"] == ""


def test_one_question_per_decision_until_it_is_answered(
    repo: DemoRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = load_config(repo.root)
    found = spec_questions.problems(cfg, "demo")
    assert len(found) == 13 and found == spec_questions.problems(cfg, "demo")
    assert found[0].startswith(
        """S1. [spec] design.md, Public interfaces, total(values): "`total(values)`". Source: """
        """"task: "sum a list"": specs/demo/task.md does not hold "sum a list". """
        "A: as the spec says (default) / B: other"
    )
    assert found[-1].startswith("12 decision(s) of the spec have no source that holds")
    assert set(found) <= set(spec_lint.problems(cfg, "demo"))
    listed = (cfg.feature_out("demo") / spec_questions.FILE).read_text(encoding="utf-8")
    assert listed.count("\nS") == 12 and "\nS12. [spec] requirements.md" in listed

    assert repo.af("note", "demo", "S1: ok") == 0
    assert repo.af("note", "demo", "S2: B: the mean of the values, rounded") == 0
    assert repo.af("note", "demo", "S40: ok") == 1
    assert repo.af("note", "demo", "asked: which error for a path? -> user: KeyError") == 0
    out = capsys.readouterr().out
    assert "S1 recorded." in out and "No spec question S40" in out
    assert "Recorded as S13: a decision this answer settles names `asked: S13`." in out

    found = spec_questions.problems(cfg, "demo")
    assert len(found) == 12 and found[1].startswith("S3. ")
    assert found[0] == (
        "design.md, Public interfaces, mean(values): the user answered S2 with "
        '"B: the mean of the values, rounded", but the spec still says what it said. '
        "Change it, and name `asked: S2` as its source"
    )
    answers = {r.id: r for r in knowledge.read(cfg, "demo") if r.kind == "answer"}
    assert answers["S2"].data["option"] == "B" and answers["S13"].text == "KeyError"
    assert [e["items"][0]["n"] for e in repo.events() if e["kind"] == "spec_answer"] == [
        "S1",
        "S2",
        "S13",
    ]

    design = repo.root / "specs" / "demo" / "design.md"
    text = design.read_text(encoding="utf-8")
    text = text.replace("| `mean(values)` | task |", "| `mean(values, digits)` | asked: S2 |")
    design.write_text(text.replace("asked: S20 |", "asked: S13 |"), encoding="utf-8")
    found = spec_questions.problems(cfg, "demo")
    assert len(found) == 10 and found[0].startswith("S3. ")


def test_the_approval_takes_the_defaults_the_user_was_shown(
    repo: DemoRepo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = load_config(repo.root)
    monkeypatch.setenv(seen.CHAT_ENV, "1")
    hook = json.dumps({"cwd": str(repo.root), "session_id": "s", "prompt": "Spec OK"})
    assert seen.evaluate(hook) == (0, "")

    assert repo.af("approve-spec", "demo") == 1
    assert "12 question(s) on the spec were written after the user's last message" in (
        capsys.readouterr().err
    )
    assert repo.af("note", "demo", "S1: ok") == 1
    assert "S1 was written after the user's last message" in capsys.readouterr().out
    assert not [r for r in knowledge.read(cfg, "demo") if r.kind == "answer"]

    assert seen.evaluate(hook) == (0, "")
    assert repo.af("approve-spec", "demo") == 0
    answers = [r for r in knowledge.read(cfg, "demo") if r.kind == "answer"]
    assert len(answers) == 12 and {r.text for r in answers} == {spec_questions.DEFAULT}
    assert not (cfg.feature_out("demo") / spec_questions.FILE).exists()
    assert spec_questions.problems(cfg, "demo") == []


def test_the_users_messages_become_the_task_text(
    repo: DemoRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_config(repo.root)
    path = said.task_path(cfg, "demo")
    path.unlink()

    def says(prompt: str, session: str = "s1") -> None:
        data = {"cwd": str(repo.root), "session_id": session, "prompt": prompt}
        assert seen.evaluate(json.dumps(data)) == (0, "")

    says("Earlier talk.", "s0")
    says("Sum a list\r\nof ints.")
    says("/framegate:feature demo")
    assert said.task_text(cfg, "demo") == ""  # outside the chat nothing is taken over

    monkeypatch.setenv(seen.CHAT_ENV, "1")
    assert said.task_text(cfg, "demo") == "Sum a list\nof ints.\n"
    assert whys(repo)["total(values)"] == ""
    says("1: ok")
    assert said.task_text(cfg, "demo") == "Sum a list\nof ints.\n\n1: ok\n"
    assert said.task_text(cfg, "other") == ""  # another task does not get these words
    # the task text is no part of what an OK covers
    assert seen.changed_files(cfg, "demo") == []


def test_the_task_text_is_not_the_chats_to_write(repo: DemoRepo) -> None:
    tool = {"file_path": str(repo.root / "specs" / "demo" / "task.md")}
    data = {"cwd": str(repo.root), "tool_name": "Write", "tool_input": tool}
    code, why = protect_paths.evaluate(json.dumps(data))
    assert code == 2 and "it holds the user's own messages" in why


def test_the_templates_have_a_source_column_and_raise_no_question(repo: DemoRepo) -> None:
    cfg = load_config(repo.root)
    spec = repo.root / "specs" / "demo"
    for mode in ("_template", "_template_bugfix", "_template_refactor"):
        for name in ("design.md", "requirements.md"):
            (spec / name).write_text(package_text("templates", "specs", mode, name), "utf-8")
        assert spec_claims.claims(cfg, "demo") == [], mode
        for file, section, starts in spec_claims.TABLES:
            found = spec_lint.tables((spec / file).read_text(encoding="utf-8"))
            here = [t for t in found if t.section.lower().startswith(section)]
            assert all(t.column(*starts) is not None for t in here), (mode, section)
