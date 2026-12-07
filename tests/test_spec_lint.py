"""`framegate spec-check`: rules in design.md without a spec ID, and "Assigned as" code that is
not in the file the spec names. Both from the retro of a C# feature."""

from __future__ import annotations

from conftest import DemoRepo
from framegate.adapters import get_adapter
from framegate.checks import spec_lint, spec_rows
from framegate.config import load_config
from framegate.orchestrator import package_text

DESIGN = """\
# Demo — Design

## Error handling
| Situation | Exception / result, where raised, what callers do | Spec ID |
|---|---|---|
| a bool argument | `TypeError` from `add`, propagates | DEMO-E-001 |
| several threads, one job fails | the first failing job by job order is rethrown | |
| a float argument | `TypeError` | DEMO-E-099 |
| | | |

## Command-line surface
| Option | Default | Given without a value | Bad value: message + exit code | Spec ID |
|---|---|---|---|---|
| `--json <path>` | none | "missing path", exit 2 | n/a | covered by DEMO-R-001 |
| `--threads N` | all cores | exit 2 | "not a number", exit 2 | see the text |
"""

EXISTING = """\

## Existing data this spec reads
| Words in the spec | Exact member / event | Set where (file: method) | Assigned as (code, copied) |
|---|---|---|---|
| his number | `Event.user` | events.py: record | `user = sender.index` |
| his id | `Event.user` | src/demo/events.py: record | `user = sender.user_id` |
| the flag | `Event.done` | events.py | n/a: never assigned, a constant |
| the score | `Event.score` | events.py: record | |
| the clock | `Clock.now` | clock.py: tick | `now += 1` |
| or-ed | `Event.any` | events.py | `a \\| b` and `x || y` |
| | | | |
"""

EVENTS = """\
def record(sender):
    user   =   sender.index
    any_ = a | b
    return x || y
"""


def spec(r: DemoRepo, name: str) -> str:
    return (r.root / "specs" / "demo" / name).read_text(encoding="utf-8")


def test_table_rows() -> None:
    assert spec_lint.split_row("| a | `x | y` | c \\| d | |") == ["a", "`x | y`", "c | d", ""]
    text = (
        "## One\n<!-- | not | a table |\n|---|---| -->\n| A | B (hint) |\n|---|:--|\n| 1 | 2 |\n\n"
    )
    text += "prose | with a pipe\n\n## Two\n| C |\n|---|\n"
    one, two = spec_lint.tables(text)
    assert (one.section, one.header, one.rows) == ("One", ["A", "B (hint)"], [["1", "2"]])
    assert (two.section, two.rows) == ("Two", [])
    assert one.column("b") == 1 and one.column("zzz") is None


def test_error_rules_need_a_spec_id(demo_repo: DemoRepo) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    assert spec_lint.problems(cfg, "demo") == []  # the demo spec has no such tables
    (r.root / "specs/demo/design.md").write_text(DESIGN, encoding="utf-8")
    found = spec_lint.spec_id_problems(cfg, "demo")
    assert len(found) == 3, found
    assert found[0].startswith(
        'design.md, Error handling, "several threads, one job fails": no spec ID.'
    )
    assert found[1] == (
        'design.md, Error handling, "a float argument": DEMO-E-099 is not an ID of requirements.md'
    )
    assert found[2].startswith('design.md, Command-line surface, "`--threads N`": no spec ID.')


def test_assigned_as_is_looked_up_in_the_code(demo_repo: DemoRepo) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    (r.root / "src/demo/events.py").write_text(EVENTS, encoding="utf-8")
    req = r.root / "specs/demo/requirements.md"
    req.write_text(spec(r, "requirements.md") + EXISTING, encoding="utf-8")
    found = spec_lint.assigned_as_problems(cfg, "demo")
    assert len(found) == 3, found
    # spacing differs from the code: fine; the wrong member is not in the file
    assert found[0].startswith(
        'requirements.md, Existing data this spec reads, "his id": '
        "`user = sender.user_id` is not in src/demo/events.py."
    )
    assert found[1].startswith(
        'requirements.md, Existing data this spec reads, "the score": "Assigned as" is empty.'
    )
    assert found[2].startswith(
        'requirements.md, Existing data this spec reads, "the clock": no source file found '
        'for "Set where" ("clock.py: tick")'
    )


def test_a_spec_from_the_templates_is_clean(demo_repo: DemoRepo) -> None:
    """The empty rows of a fresh template copy are not problems, and the templates have the
    columns the checks read."""
    r = demo_repo
    for name in ("requirements.md", "design.md"):
        text = package_text("templates", "specs", "_template", name)
        (r.root / "specs/demo" / name).write_text(text, encoding="utf-8")
    assert spec_lint.problems(load_config(r.root), "demo") == []
    design = spec_lint.tables(spec(r, "design.md"))
    assert [t.section for t in design if t.column("spec id") is not None] == [
        "Error handling",
        "Command-line surface",
    ]
    existing = [t for t in spec_lint.tables(spec(r, "requirements.md")) if t.column("assigned as")]
    assert len(existing) == 1 and existing[0].column("set where") == 2


def test_approve_spec_refuses_until_fixed_or_forced(demo_repo: DemoRepo, capsys) -> None:
    r = demo_repo
    design = r.root / "specs/demo/design.md"
    before = design.read_text(encoding="utf-8")
    design.write_text(DESIGN, encoding="utf-8")
    assert r.af("spec-check", "demo") == 1
    assert "Spec check: 3 problem(s)" in capsys.readouterr().out
    assert r.af("approve-spec", "demo") == 1
    err = capsys.readouterr()
    assert "Spec check: 3 problem(s); fix the spec" in err.out + err.err
    assert not [e for e in r.events() if e["kind"] == "spec_approved"]
    check = [e for e in r.events() if e["kind"] == "spec_check"][-1]
    assert check["forced"] is False and len(check["problems"]) == 3

    assert r.af("approve-spec", "demo", "--force") == 0
    assert [e for e in r.events() if e["kind"] == "spec_check"][-1]["forced"] is True
    assert [e for e in r.events() if e["kind"] == "spec_approved"]

    design.write_text(before, encoding="utf-8")
    assert r.af("spec-check", "demo") == 0
    assert capsys.readouterr().out.strip().endswith("Spec check: OK")


FIXTURES = """\
# Demo — Requirements

Feature code: DEMO

## Requirements
| ID | Requirement | Acceptance criterion |
|---|---|---|
| DEMO-R-001 | an order review holds the refund | given a cancelled order then > 0 |

## Edge cases
| ID | Situation | Expected behavior | Decided by (method, when) |
|---|---|---|---|
| DEMO-E-001 | the likely span is empty | NaN | |
| DEMO-E-002 | the outer span is unknown | the start, not clipped | |
| DEMO-E-003 | a blocked order | no review | |
| DEMO-E-004 | no order at all | empty list | |
| DEMO-E-005 | | | |

## Test data and fixtures
| ID | Data (seed / file / generator) | Observable | Measured with | Zero cases allowed |
|---|---|---|---|---|
{rows}
"""


def test_every_edge_case_needs_a_fixture_row(demo_repo: DemoRepo) -> None:
    """Seen live (a C# feature): the pinned data held none of three cases the
    spec named, the fixture table had rows per requirement group only, and the test writer
    and the test reviewer asked about the gaps five times."""
    r = demo_repo
    cfg = load_config(r.root)
    path = r.root / "specs/demo/requirements.md"

    def found(rows: str) -> list[str]:
        path.write_text(FIXTURES.format(rows=rows), encoding="utf-8")
        return spec_lint.edge_case_fixture_problems(cfg, "demo")

    # nothing pinned (the template's empty row): every test builds its own inputs
    assert found("| DEMO-R-001 | | | | no |") == []
    got = found("| DEMO-R-001 | seed 39, slot 10 | 2 order reviews | scan 2026-11-12 | no |")
    assert [x.split(": ")[1].split(" has")[0] for x in got] == [
        f"edge case DEMO-E-00{n}" for n in (1, 2, 3, 4)
    ]
    assert 'or write "unit-only: ' in got[0]
    # one row may name several IDs; a unit-only row needs no data
    rows = (
        "| DEMO-R-001, DEMO-E-003 | seed 39, slot 10 | 2 order reviews | scan | no |\n"
        "| DEMO-E-001..E-002 | unit-only: calculator test: no data has an empty span | | | no |\n"
    )
    (problem,) = found(rows)
    assert "edge case DEMO-E-004 has no row" in problem
    assert found(rows + "| E-004 | unit-only: empty data set | | | yes |") == []
    assert spec_lint.listed_ids("XXX-E-001, E-003 to E-005; XXX-R-002") == {
        "XXX-E-001",
        "XXX-E-003",
        "XXX-E-004",
        "XXX-E-005",
        "XXX-R-002",
    }
    assert spec_lint.listed_ids("E-002", "ABC") == {"ABC-E-002"}


DOC_ROWS = """\
## Requirements
| ID | Requirement | Acceptance criterion |
|---|---|---|
| DEMO-R-001 | add() has a docstring that names the units | the doc string says "metres" |
| DEMO-R-002 | the module keeps a code comment on the cache | |
| DEMO-R-003 | a comment in the function explains the clamp | |
| DEMO-R-004 | the stub says `\"\"\"Return the sum.\"\"\"` | |
| DEMO-R-005 | commented-out code is removed | no line starts with `# x =` |
| DEMO-R-006 | a bad name is refused | `ValueError("see the docstring")` |
| DEMO-R-007 | the log line reads 'comment saved' | |
| DEMO-R-008 | the parser skips # comments in the config | a line `# x` gives no key |
| DEMO-R-009 | docs/usage.md describes the flag | |

## Edge cases
| ID | Situation | Expected behavior |
|---|---|---|
| DEMO-E-001 | an empty name | the XML doc of Add lists it |
"""


def test_a_requirement_on_docstring_or_comment_text_fails(demo_repo: DemoRepo) -> None:
    r = demo_repo
    (r.root / "specs/demo/requirements.md").write_text(DOC_ROWS, encoding="utf-8")
    found = spec_lint.doc_text_problems(load_config(r.root), "demo")
    assert [x.split(": ")[0] for x in found] == [
        f"requirements.md, Requirements, DEMO-R-00{n}" for n in (1, 2, 3, 4)
    ] + ["requirements.md, Edge cases, DEMO-E-001"]
    assert found[0].endswith("Drop it, or put a doc file change under ## Proposed doc updates")


CI_SPEC = """\
## Pipeline follow-up
<!-- a new test selection for CI -->
{follow_up}

## Test data and fixtures
| ID | Data | Observable |
|---|---|---|
| DEMO-R-001 | `tests/test_new.py::test_x`, tests/data/rows.csv | |
"""


def test_a_new_test_file_the_ci_does_not_list_warns(demo_repo: DemoRepo) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    req = r.root / "specs/demo/requirements.md"
    req.write_text(CI_SPEC.format(follow_up="None."), encoding="utf-8")
    assert spec_lint.warnings(cfg, "demo") == []  # no CI file
    ci = r.root / ".github/workflows/ci.yml"
    ci.parent.mkdir(parents=True)
    ci.write_text("run: pytest tests/\n", encoding="utf-8")
    assert spec_lint.warnings(cfg, "demo") == []  # the CI runs the folder
    (r.root / "tests").mkdir(exist_ok=True)
    (r.root / "tests/test_old.py").write_text("", encoding="utf-8")
    ci.write_text("run: pytest tests/test_old.py\n", encoding="utf-8")
    (found,) = spec_lint.warnings(cfg, "demo")
    assert (
        "adds tests/test_new.py, and the CI runs only" in found
        and ".github/workflows/ci.yml" in found
    )
    req.write_text(
        CI_SPEC.format(follow_up="- .github/workflows/ci.yml: run test_new.py"), encoding="utf-8"
    )
    assert spec_lint.warnings(cfg, "demo") == []


INTERFACES = """\
# Demo — Design

## Public interfaces
add(a: int, b: int) -> int
| New / changed member | Shape from (task / code: <pattern> / docs: <file> / asked) |
|---|---|
| `add(a: int, b: int = 0) -> int` | {source} |
| `class Sum`, field `total` | code: as `Count` in src/demo/count.py |
| | |
"""


def test_a_public_member_says_where_its_shape_comes_from(demo_repo: DemoRepo) -> None:
    """Seen live: a spec dialogue chose a default value and a signature itself; the owner
    had decided another one and was never asked."""
    r = demo_repo
    cfg = load_config(r.root)
    adapter = get_adapter(cfg)
    design = r.root / "specs/demo/design.md"

    def found(source: str, text: str = INTERFACES) -> list[str]:
        design.write_text(text.format(source=source), encoding="utf-8")
        return spec_lint.interface_source_problems(cfg, "demo", adapter)

    for ok in ("task", "`asked`", "asked (question 2)", "docs: docs/api.md", "code: like `sub`"):
        assert found(ok) == [], ok
    for bad in ("", "decided", "sensible default", "code", "docs:"):
        (problem,) = found(bad)
        assert problem.startswith(
            'design.md, Public interfaces, "`add(a: int, b: int = 0) -> int`": no source'
        ), bad
        assert "a question to the user first" in problem
    assert r.af("spec-check", "demo") == 1
    # a public name of the stubs without a row; a private one needs none
    stub = r.root / "src/demo/__init__.py"
    stub.write_text(
        stub.read_text(encoding="utf-8")
        + "\n\ndef neg(a: int) -> int:\n    raise NotImplementedError\n"
        + "\n\ndef _help() -> None:\n    raise NotImplementedError\n",
        encoding="utf-8",
    )
    (problem,) = found("task")
    assert problem.startswith(
        "design.md, Public interfaces: the stubs add `neg` (src/demo/__init__.py:"
    )
    # a "None." row is no member; a design without the column (an older template): not checked
    none = INTERFACES.split("| `add")[0] + "| None. | |\n"
    assert len(found("", none)) == 2  # the stubs' add and neg
    assert spec_lint.interface_source_problems(cfg, "demo") == []
    assert found("", "## Public interfaces\nadd(a: int, b: int) -> int\n") == []
    for kind in ("_template", "_template_bugfix", "_template_refactor"):
        (table,) = [
            t
            for t in spec_lint.tables(package_text("templates", "specs", kind, "design.md"))
            if t.section == "Public interfaces"
        ]
        assert table.column("shape from") == 1, kind


ROWS = """\

## Edge cases
| ID | Situation | Expected behavior |
|---|---|---|
| DEMO-E-002 | a NaN argument | Undefined and untested |
| DEMO-E-003 | an unset key | raises KeyError matching "undefined" |
| DEMO-E-004 | an undefined name in the input | returned as it is |

## Test data and fixtures
- `tests/test_old.py::TestA::test_x` and `::test_y` (unchanged)
- `tests/test_old.py::TestA::test_x`, `tests/test_old.py::TestB` (unchanged)
- `tests/test_old.py::TestB::test_z` (unchanged)

| ID | Data | Observable |
|---|---|---|
| DEMO-E-004 | unit-only: no test: left open | none |
"""
SOURCES = """\
## Error handling
| Situation | Exception / result | Spec ID | Source (task / code: <file>:<symbol> / docs: <file> / asked) |
|---|---|---|---|
| a bool | `TypeError` | DEMO-E-001 | task |
| a float | `TypeError` | DEMO-E-001 | `code: src/demo/__init__.py:add` |
| a str | `TypeError` | DEMO-E-001 | docs: docs/api.md |
| a list | `TypeError` | DEMO-E-001 | asked |
| a dict | `ValueError("no dicts")` | DEMO-E-001 | |
| a set | `ValueError` | DEMO-E-001 | code: as the others |
"""  # noqa: E501


def test_an_id_on_an_untested_case_and_two_tests_on_a_line_are_refused(
    demo_repo: DemoRepo,
) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    req = r.root / "specs/demo/requirements.md"
    req.write_text(spec(r, "requirements.md") + ROWS, encoding="utf-8")
    untested = spec_rows.untested_id_problems(cfg, "demo")
    assert [x.split(":")[0] for x in untested] == [
        "requirements.md, Edge cases, DEMO-E-002",
        "requirements.md, Test data and fixtures, DEMO-E-004",
    ]
    assert untested[0].endswith("Drop the ID (a case left open has none), or define the behaviour")
    named = spec_rows.named_test_line_problems(cfg, "demo")
    assert len(named) == 2, named
    assert "a test named without its file" in named[0]
    assert "more than one existing test on a line" in named[1]
    assert set(untested + named) <= set(spec_lint.problems(cfg, "demo"))


def test_a_refusal_needs_a_source(demo_repo: DemoRepo) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    (r.root / "specs/demo/design.md").write_text(SOURCES, encoding="utf-8")
    found = spec_rows.refusal_source_problems(cfg, "demo")
    assert len(found) == 2 and found == spec_lint.problems(cfg, "demo"), found
    assert found[0].startswith('design.md, Error handling, "a dict": no source for this refusal')
    assert found[0].endswith("is a question to the user first")
    assert '"a set": no source for this refusal ("code: as the others")' in found[1]
    (r.root / "specs/demo/design.md").write_text(DESIGN, encoding="utf-8")
    assert spec_rows.refusal_source_problems(cfg, "demo") == []  # no column: an older spec
    for mode in ("_template", "_template_bugfix", "_template_refactor"):
        text = package_text("templates", "specs", mode, "design.md")
        (r.root / "specs/demo/design.md").write_text(text, encoding="utf-8")
        assert spec_rows.refusal_source_problems(cfg, "demo") == []
        errors = [t for t in spec_lint.tables(text) if t.section == "Error handling"]
        assert errors and errors[0].column("source") == 3


DOMAIN = """\
# Design

## Input domain and copy semantics
| Member | Parameter | Valid domain | Outside the domain (NaN, null, undefined enum, ...) | Copy |
|---|---|---|---|---|
| `build` | `risk` | `None` or a result | an unknown status is an error; an `ok` result with a `None` field is undefined and untested | new dict |
| `Field` | `flag` | `bool` | not validated (undefined; cannot occur: every caller passes a literal) | n/a |
| `build` | `name` | a str | `"undefined"` is a legal name | n/a |
"""  # noqa: E501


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
