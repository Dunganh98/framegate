from __future__ import annotations

from conftest import DemoRepo
from framegate.checks import spec_lint, spec_sources
from framegate.config import load_config
from framegate.state import log_event

DESIGN = """\
# Demo — Design

## Public interfaces
| New / changed member | Shape from (task / code: <pattern> / docs: <file> / asked) |
|---|---|
| `add(a, b, round_to=None)` | asked (the user wants rounding) |
| `subtract_all(values)` | docs: docs/api.md |
| `multiply_many(values)` | code: `add` |
| `_helper(x)` | code: `add` |
| none | task |

## Input domain and copy semantics
| Member | Parameter | Valid domain | Outside the domain (NaN, null, ...) | Copy |
|---|---|---|---|---|
| `add` | `a` | an int | a float raises `TypeError`; a str is dropped | n/a |
| `add` | `b` | an int | cannot occur: the only caller passes `len(x)` | n/a |
| `add` | `round_to` | an int | a float raises `TypeError` (asked) | n/a |
| `add` | `c` | an int | `TypeError` (see Error handling) | n/a |
| `add` | `d` | an int | n/a | n/a |
"""


def test_a_new_public_name_must_be_where_its_source_says(demo_repo: DemoRepo) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    (r.root / "specs/demo/design.md").write_text(DESIGN, encoding="utf-8")
    (r.root / "docs").mkdir(exist_ok=True)
    (r.root / "docs/api.md").write_text("Nothing on it.\n", encoding="utf-8")
    found = spec_sources.claimed_name_problems(cfg, "demo")
    assert [f.split(": a new public name")[0] for f in found] == [
        "design.md, Public interfaces, `add`",
        "design.md, Public interfaces, `round_to`",
        "design.md, Public interfaces, `subtract_all`",
        "design.md, Public interfaces, `values`",
    ]
    assert "no note of what the user said holds it" in found[0]
    assert "framegate note demo 'asked:" in found[0]
    assert "docs/api.md does not hold it" in found[2]
    assert set(found) <= set(spec_lint.problems(cfg, "demo"))

    note = "asked: the argument? -> user: add(a, b, round_to=None)"
    log_event(cfg, "demo", "chat_note", text=note)
    (r.root / "docs/api.md").write_text("`subtract_all(values)` exists.\n", encoding="utf-8")
    assert spec_sources.claimed_name_problems(cfg, "demo") == []

    brief = cfg.feature_out("demo") / spec_sources.BRIEF
    brief.parent.mkdir(parents=True, exist_ok=True)
    brief.write_text("**Plan**\n1. add\n\n**Questions**\n- None.\n", encoding="utf-8")
    found = spec_sources.claimed_name_problems(cfg, "demo")
    assert len(found) == 2 and "`multiply_many`" in found[0] and "you chose this name" in found[0]
    # the plan line is no place where the user decides on a name
    brief.write_text("**Plan**\n1. `multiply_many(values)`\n\n**Questions**\n", encoding="utf-8")
    assert len(spec_sources.claimed_name_problems(cfg, "demo")) == 2
    brief.write_text(
        "**Decisions I made for you** — `multiply_many(values)`\n\n**Questions**\n- None.\n",
        encoding="utf-8",
    )
    assert spec_sources.claimed_name_problems(cfg, "demo") == []


FENCED = """\
# Demo — Design

## Public interfaces
```python
# changed
def add(a, b, round_to=None): ...
```

| New / changed member | Shape from (task / code: <pattern> / docs: <file> / asked) |
|---|---|
| `add(a, b, round_to=None)` | code: the style of `subtract`; names asked (answer 1) |
"""


def test_a_fenced_comment_is_no_heading_and_every_source_of_a_cell_counts(
    demo_repo: DemoRepo,
) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    (r.root / "specs/demo/design.md").write_text(FENCED, encoding="utf-8")
    assert [t.section for t in spec_lint.tables(FENCED)] == ["Public interfaces"]
    brief = cfg.feature_out("demo") / spec_sources.BRIEF
    brief.parent.mkdir(parents=True, exist_ok=True)
    plan = "**Plan**\n1. `add(a, b, round_to=None)`\n\n**Questions**\n- None.\n"
    brief.write_text(plan, encoding="utf-8")
    found = spec_sources.claimed_name_problems(cfg, "demo")
    assert len(found) == 2 and "`round_to`" in found[1], found
    assert "no note of what the user said holds it" in found[1]
    log_event(cfg, "demo", "chat_note", text="asked: its name? -> user: add, round_to")
    assert spec_sources.claimed_name_problems(cfg, "demo") == []


def test_an_outcome_outside_the_domain_needs_a_source(demo_repo: DemoRepo) -> None:
    r = demo_repo
    cfg = load_config(r.root)
    (r.root / "specs/demo/design.md").write_text(DESIGN, encoding="utf-8")
    found = spec_sources.unsourced_outcome_problems(cfg, "demo")
    assert len(found) == 3, found
    assert found[0].startswith('design.md, Input domain and copy semantics, add.a: "a float')
    assert found[0].endswith("it is a question to the user first")
    # `cannot occur:` names code that is there; `asked` is in a note or a question of the brief
    assert "add.b" in found[1] and "names no code that makes it so" in found[1]
    assert (
        "add.round_to" in found[2] and "no question of spec_brief.md names `round_to`" in found[2]
    )
    design = DESIGN.replace("passes `len(x)`", "is `add` (src/demo/__init__.py)")
    (r.root / "specs/demo/design.md").write_text(design, encoding="utf-8")
    brief = cfg.feature_out("demo") / spec_sources.BRIEF
    brief.parent.mkdir(parents=True, exist_ok=True)
    brief.write_text("**Questions**\n1. `round_to` as a float: A: raise / B: round\n", "utf-8")
    assert len(spec_sources.unsourced_outcome_problems(cfg, "demo")) == 1
