from __future__ import annotations

import re

from framegate.checks.spec_lint import _NONE_ROW, _QUOTED, _cell, _clip, _read, tables
from framegate.checks.spec_rows import _OPEN
from framegate.config import Config
from framegate.state import GitError, git, read_events

BRIEF = "spec_brief.md"
_KIND = re.compile(r"^[`*\s]*(task|asked|code|docs)\b", re.I)
_DOC = re.compile(r"^[`*\s]*docs\b[`*\s]*:\s*`?([\w./\\-]*\w\.\w+)", re.I)
_CODE = re.compile(r"`([^`]+)`")
_NAME = re.compile(r"(?<!\w)[A-Za-z]\w{2,}")
#: a default value, a type annotation, a return type: no names of the member
_VALUE = re.compile(r"=[^,)]*|->.*$|:\s*[^,)=]+")
_QUESTIONS = re.compile(r"^\W*questions?\W*$", re.I | re.M)
_SOURCED = re.compile(
    r"\b(?:task|asked)\b|\b(?:code|docs)\s*`?\s*:\s*\S|\bsee\s+(?:the\s+)?error\s+handling\b", re.I
)
_CANNOT = re.compile(r"\bcannot\s+occur\s*:\s*\S", re.I)
_EMPTY = re.compile(r"^[`*\s]*(?:none|n/?a|-+|—)?[`*\s.]*$", re.I)
NAME_HOW = {
    "said": (
        "no note of what the user said holds it. Ask the user for the name, or record their "
        "words: `framegate note {f} 'asked: <question> -> user: <answer>'` (`task: <the "
        "task's words>` for the task text)"
    ),
    "docs": "{doc} does not hold it. Name the file that does, or ask the user for the name",
    "code": (
        "you chose this name. Name it in {brief} (a question, or a decision you made), so the "
        "user sees it before the spec is approved"
    ),
}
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


def _said(cfg: Config, feature: str, brief: str) -> str:
    events = read_events(cfg, feature)
    notes = [str(e.get("text") or "") for e in events if e.get("kind") == "chat_note"]
    m = _QUESTIONS.search(brief)
    return "\n".join([*notes, brief[m.end() :] if m else ""])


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
            kind = _KIND.match(source)
            if not member or _NONE_ROW.match(member) or not kind:
                continue
            names = {
                n
                for code in _CODE.findall(member)
                for n in _NAME.findall(_VALUE.sub("", code))
                if not n.startswith("_")
            }
            new = sorted(n for n in names if _is_new(cfg, n))
            how = kind.group(1).lower()
            if how in ("task", "asked"):
                said = _said(cfg, feature, brief) if said is None else said
                missing, why = [n for n in new if not _word(n, said)], NAME_HOW["said"]
            elif how == "docs":
                doc = _DOC.match(source)
                rel = doc.group(1).replace("\\", "/") if doc else ""
                text = _read(cfg.root / rel) if rel else ""
                missing = [n for n in new if not _word(n, text)] if text else []
                why = NAME_HOW["docs"].format(doc=rel)
            else:
                missing = [n for n in new if not _word(n, brief)] if brief else []
                why = NAME_HOW["code"].format(brief=BRIEF)
            for name in missing:
                problems.append(
                    f"design.md, {table.section}, `{name}`: a new public name with the source "
                    f'"{_clip(source, 30)}", but {why.format(f=feature)}'
                )
    return problems


def unsourced_outcome_problems(cfg: Config, feature: str) -> list[str]:
    problems = []
    for table in tables(_read(cfg.spec_dir(feature) / "design.md")):
        col = table.column("outside")
        if col is None or not table.section.lower().startswith("input domain"):
            continue
        for row in table.rows:
            cell = _cell(row, col)
            parts = [p for p in cell.split(";") if not _EMPTY.match(p)]
            if not parts or _SOURCED.search(cell) or all(_CANNOT.search(p) for p in parts):
                continue
            if _OPEN.search(_QUOTED.sub(" ", cell)):
                continue  # spec_rows.undefined_input_problems names it
            who = ".".join(c for c in (x.strip("`* ") for x in row[:2]) if c)
            problems.append(
                f'design.md, {table.section}, {who}: "{_clip(cell)}" says what happens for an '
                f"input outside the valid domain, but not who says so. {OUTCOME_HOW}"
            )
    return problems


def problems(cfg: Config, feature: str) -> list[str]:
    return [*claimed_name_problems(cfg, feature), *unsourced_outcome_problems(cfg, feature)]
