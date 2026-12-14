from __future__ import annotations

import re

from framegate import said
from framegate.checks.spec_lint import (
    _NONE_ROW,
    _QUOTED,
    _cell,
    _clip,
    _read,
    _source_files,
    tables,
)
from framegate.checks.spec_rows import _OPEN
from framegate.config import Config
from framegate.state import GitError, git, read_events

BRIEF = "spec_brief.md"
#: every source a cell names (`code: <pattern>; names asked` names two)
_KIND = re.compile(r"\b(task|asked)\b|\b(code|docs)\b[`*\s]*:", re.I)
_DOC = re.compile(r"\bdocs\b[`*\s]*:\s*`?([\w./\\-]*\w\.\w+)", re.I)
_CODE = re.compile(r"`([^`]+)`")
_NAME = re.compile(r"(?<!\w)[A-Za-z]\w{2,}")
#: a default value, a type annotation, a return type: no names of the member
_VALUE = re.compile(r"=[^,)]*|->.*$|:\s*[^,)=]+")
_QUESTIONS = re.compile(r"^\W*questions?\b", re.I)
_DECISIONS = re.compile(r"^\W*decisions?\s+i\s+made\b", re.I)
#: the next part of the brief: a bold label or a heading at the start of a line
_LABEL = re.compile(r"^\s*(?:\*\*|#+\s)")
_ASKED = re.compile(r"\basked\b", re.I)
_SOURCED = re.compile(
    r"\b(?:task|asked)\b|\b(?:code|docs)\s*`?\s*:\s*\S|\bsee\s+(?:the\s+)?error\s+handling\b", re.I
)
_CANNOT = re.compile(r"\bcannot\s+occur\s*:\s*(?=\S)", re.I)
_EMPTY = re.compile(r"^[`*\s]*(?:none|n/?a|-+|—)?[`*\s.]*$", re.I)
NAME_HOW = {
    "said": (
        "no note of what the user said holds it. Ask the user for the name, or record their "
        "words: `framegate note {f} 'asked: <question> -> user: <answer>'` (`task: <the "
        "task's words>` for the task text)"
    ),
    "docs": "{doc} does not hold it. Name the file that does, or ask the user for the name",
    "code": (
        "you chose this name. Name it in {brief} under its questions or the decisions you "
        "made (the plan line does not count), so the user sees it before the spec is approved"
    ),
}
CANNOT_HOW = (
    "says the input cannot occur, but names no code that makes it so. Name it (a source file, "
    "or in backticks a caller or a guard that is in the source), so a reader can check it; "
    "when no code does, say what happens for the input"
)
ASKED_HOW = (
    "says the user answered it (`asked`), but no note of what the user said and no question of "
    "{brief} names {names}. Ask the user, or record their words: `framegate note {f} 'asked: "
    "<question> -> user: <answer>'`"
)
OUTCOME_HOW = (
    "Add where it comes from (`task`, `asked`, `docs: <file>`, `code: <file>:<symbol>` for "
    "existing code that does this, or `see Error handling`), or write `cannot occur: <why>`; "
    "when none of them says what happens, it is a question to the user first"
)


def _word(name: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text) is not None


def _is_new(cfg: Config, name: str) -> bool:
    try:
        git(cfg, "grep", "-q", "-w", "-F", "-e", name, "HEAD", "--", *cfg.src_roots)
    except GitError:
        return True
    return False


def _in_source(cfg: Config, name: str) -> bool:
    try:
        git(cfg, "grep", "-q", "-w", "-F", "--untracked", "-e", name, "--", *cfg.src_roots)
    except GitError:
        return False
    return True


def _part(brief: str, start: re.Pattern[str]) -> str:
    lines = brief.splitlines()
    for i, line in enumerate(lines):
        if start.match(line):
            rest = range(i + 1, len(lines))
            end = next((j for j in rest if _LABEL.match(lines[j])), len(lines))
            return "\n".join(lines[i:end])
    return ""


def _said(cfg: Config, feature: str, brief: str) -> str:
    events = read_events(cfg, feature)
    notes = [str(e.get("text") or "") for e in events if e.get("kind") == "chat_note"]
    return "\n".join([*notes, _part(brief, _QUESTIONS), said.task_text(cfg, feature)])


def _names(code: str) -> set[str]:
    return {n for c in _CODE.findall(code) for n in _NAME.findall(_VALUE.sub("", c))}


def claimed_name_problems(cfg: Config, feature: str) -> list[str]:
    brief = _read(cfg.feature_out(feature) / BRIEF)
    said = None
    problems = []
    for table in tables(_read(cfg.spec_dir(feature) / "design.md")):
        col = table.column("shape")
        if col is None or not table.section.lower().startswith("public interfaces"):
            continue
        for row in table.rows:
            member, source = _cell(row, 0), _cell(row, col)
            kinds = {(m.group(1) or m.group(2)).lower() for m in _KIND.finditer(source)}
            if not member or _NONE_ROW.match(member) or not kinds:
                continue
            new = sorted(n for n in _names(member) if not n.startswith("_") and _is_new(cfg, n))
            # a name is fine where one of the sources the cell names holds it
            held, why = [], ""
            if "code" in kinds:
                if not brief:
                    continue
                held.append(_part(brief, _DECISIONS) + "\n" + _part(brief, _QUESTIONS))
                why = NAME_HOW["code"].format(brief=BRIEF)
            if "docs" in kinds:
                doc = _DOC.search(source)
                rel = doc.group(1).replace("\\", "/") if doc else ""
                text = _read(cfg.root / rel) if rel else ""
                if not text:
                    continue
                held.append(text)
                why = NAME_HOW["docs"].format(doc=rel)
            if kinds & {"task", "asked"}:
                said = _said(cfg, feature, brief) if said is None else said
                held.append(said)
                why = NAME_HOW["said"]
            for name in (n for n in new if not any(_word(n, text) for text in held)):
                problems.append(
                    f"design.md, {table.section}, `{name}`: a new public name with the source "
                    f'"{_clip(source, 30)}", but {why.format(f=feature)}'
                )
    return problems


def _cites_code(cfg: Config, reason: str) -> bool:
    if _source_files(cfg, reason):
        return True
    return any(_in_source(cfg, n) for n in sorted(_names(reason)))


def unsourced_outcome_problems(cfg: Config, feature: str) -> list[str]:
    brief = _read(cfg.feature_out(feature) / BRIEF)
    said = None
    problems = []
    for table in tables(_read(cfg.spec_dir(feature) / "design.md")):
        col = table.column("outside")
        if col is None or not table.section.lower().startswith("input domain"):
            continue
        for row in table.rows:
            cell = _cell(row, col)
            parts = [p for p in cell.split(";") if not _EMPTY.match(p)]
            who = ".".join(c for c in (x.strip("`* ") for x in row[:2]) if c)
            where = f"design.md, {table.section}, {who}"
            cannot = _CANNOT.search(cell)
            if cannot and not _cites_code(cfg, cell[cannot.end() :]):
                problems.append(f'{where}: "{_clip(cell)}" {CANNOT_HOW}')
            names = sorted(_names(_cell(row, 1)))
            if names and _ASKED.search(_QUOTED.sub(" ", cell)):
                said = _said(cfg, feature, brief) if said is None else said
                if not any(_word(n, said) for n in names):
                    listed = ", ".join(f"`{n}`" for n in names)
                    how = ASKED_HOW.format(brief=BRIEF, names=listed, f=feature)
                    problems.append(f'{where}: "{_clip(cell)}" {how}')
            if not parts or _SOURCED.search(cell) or all(_CANNOT.search(p) for p in parts):
                continue
            if _OPEN.search(_QUOTED.sub(" ", cell)):
                continue  # spec_rows.undefined_input_problems names it
            problems.append(
                f'design.md, {table.section}, {who}: "{_clip(cell)}" says what happens for an '
                f"input outside the valid domain, but not who says so. {OUTCOME_HOW}"
            )
    return problems


def problems(cfg: Config, feature: str) -> list[str]:
    from framegate import spec_questions
    from framegate.checks import spec_claims

    found = [
        *claimed_name_problems(cfg, feature),
        *unsourced_outcome_problems(cfg, feature),
        *spec_claims.column_problems(cfg, feature),
        *spec_questions.problems(cfg, feature),
    ]
    said.close(cfg, feature)
    return found
