"""Spec checks at approval (spec_lint.problems): an ID on an untested case, two existing
tests on one line of "Test data and fixtures", an input the design leaves open without
saying why it cannot occur."""

from __future__ import annotations

import re

from framegate.checks import spec_text
from framegate.checks.spec_lint import (
    _QUOTED,
    _REQUIREMENT_SECTIONS,
    _cell,
    _clip,
    _read,
    _section,
    tables,
)
from framegate.config import Config

_UNTESTED = re.compile(
    r"\buntested\b|\bnot\s+tested\b|\bno\s+tests?\b|\bundefined\s+(?:by\s+design|behaviou?r)\b"
    r"|\b(?:left|stays|remains|behaviou?r\s+is|result\s+is|outcome\s+is)\s+undefined\b",
    re.I,
)
_OPEN = re.compile(r"\bundefined\b|\buntested\b|\bnot\s+(?:defined|tested|handled)\b", re.I)
_CANNOT = re.compile(r"\bcannot\s+occur\s*:\s*\S", re.I)
OPEN_HOW = (
    "Write `cannot occur: <why>` (what in the code or the configuration rules it out; look "
    "for a config key, a default or a caller that produces it), or say what happens then; "
    "when neither the code nor the task says, it is a question to the user first"
)


def untested_id_problems(cfg: Config, feature: str) -> list[str]:
    """Rows with a spec ID whose own text says the case is untested or undefined."""
    problems = []
    for table in tables(_read(cfg.spec_dir(feature) / "requirements.md")):
        id_col = table.column("id")
        section = table.section.lower()
        data = section.startswith("test data")
        if id_col is None or not (data or section.startswith(_REQUIREMENT_SECTIONS)):
            continue
        for row in table.rows:
            ids = re.findall(cfg.id_pattern, _cell(row, id_col))
            text = _QUOTED.sub(" ", " ".join(c for i, c in enumerate(row) if i != id_col))
            m = _UNTESTED.search(text)
            if ids and m:
                problems.append(
                    f"requirements.md, {table.section}, {', '.join(ids)}: the row says "
                    f'"{m.group(0)}", but every ID gets a test. Drop the ID (a case left open '
                    "has none), or define the behaviour"
                )
    return problems


def named_test_line_problems(cfg: Config, feature: str) -> list[str]:
    """Lines of "Test data and fixtures" that name two existing tests, or one without its file."""
    from framegate.checks.named_tests import SECTION

    text = _read(cfg.spec_dir(feature) / "requirements.md")
    folder = re.escape(cfg.paths.tests.replace("\\", "/").strip("/"))
    full = re.compile(rf"`{folder}/[^`\s:]+::\w+(?:::\w+)?`")
    short = re.compile(r"`::\w+(?:::\w+)?`")
    problems = []
    for line in _section(text, SECTION).replace("\\", "/").splitlines():
        where = f'requirements.md, {SECTION}, "{_clip(line.strip())}"'
        if short.search(line):
            problems.append(
                f"{where}: a test named without its file. Write `{cfg.paths.tests}/<file>::"
                "<Class>::<test>`, on a line of its own"
            )
        elif len(full.findall(line)) > 1:
            problems.append(
                f"{where}: more than one existing test on a line. One test per line, so "
                "`(unchanged)` after it belongs to that test only"
            )
    return problems


def undefined_input_problems(cfg: Config, feature: str) -> list[str]:
    problems = []
    for table in tables(_read(cfg.spec_dir(feature) / "design.md")):
        col = table.column("outside")
        if col is None or not table.section.lower().startswith("input domain"):
            continue
        for row in table.rows:
            parts = [(p, _OPEN.search(_QUOTED.sub(" ", p))) for p in _cell(row, col).split(";")]
            reasons = sum(1 for p, said in parts if _CANNOT.search(p) and not said)
            left = [(p, said) for p, said in parts if said and not _CANNOT.search(p)]
            for part, said in left[: len(left) - reasons] if reasons else left:
                who = ".".join(c for c in (x.strip("`* ") for x in row[:2]) if c)
                problems.append(
                    f'design.md, {table.section}, {who}: "{_clip(part.strip())}" leaves '
                    f'an input open ("{said.group(0)}"). {OPEN_HOW}'
                )
    return problems


def problems(cfg: Config, feature: str) -> list[str]:
    return [
        *undefined_input_problems(cfg, feature),
        *untested_id_problems(cfg, feature),
        *named_test_line_problems(cfg, feature),
        *spec_text.doc_line_problems(cfg, feature),
    ]
