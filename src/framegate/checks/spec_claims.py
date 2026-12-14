"""Every decision a spec states that a caller or stored data can observe names where it comes
from, and the source is looked up: the task's words in task.md, a symbol or a quoted text in
a source file, a value in a doc, a project knowledge record, a recorded answer. A decision
whose source does not hold is a claim with a `why` (spec_questions asks the user)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from framegate import defaults, knowledge, project_knowledge, repo_index, said, uses
from framegate.adapters import get_adapter
from framegate.adapters.base import LanguageAdapter
from framegate.checks.named_tests import SECTION as TESTS
from framegate.checks.spec_lint import _NONE_ROW, _cell, _read, _section, _source_files, tables
from framegate.config import Config, ConfigError

FORMS = (
    '`task: "<the task\'s words>"`, `code: <file>:<symbol>`, `docs: <file>`, '
    "`knowledge: P<n>` or `asked: S<n>`"
)
NO_COLUMN = (
    "{file}, {section}: the table has no `Source` column, so its rows cannot name where "
    "their decisions come from. Add it as the last column (`| ... | Source |`) and fill it "
    "per row: {forms}"
)
QUESTION, WHO = "spec question", "spec"
#: spec file, start of the section's title, starts of the source column's title, starts of
#: the titles of the columns that state the decision
TABLES = (
    ("design.md", "public interfaces", ("shape", "source"), ()),
    ("design.md", "error handling", ("source",), ("exception",)),
    ("design.md", "command-line surface", ("source",), ("default", "given", "bad value")),
    ("design.md", "fix", ("source",), ("design choice",)),
    ("requirements.md", "edge cases", ("source",), ("expected",)),
    ("requirements.md", "reproduction", ("source",), ("expected",)),
)
_FILE = r"`?([\w./\\-]*\w\.\w+)`?"
_QUOTE = r"[\"“]([^\"”]+)[\"”]"
_LABEL = r"\b{}\b[`*\s]*"
#: the forms of a source, the quoted ones first: what one takes, the next does not read
_FORMS = tuple(
    (kind, re.compile(_LABEL.format(word) + rest, re.I))
    for kind, word, rest in (
        ("task", "task", rf":\s*{_QUOTE}"),
        ("code text", "code", rf":\s*{_FILE}\s*:?\s*{_QUOTE}"),
        ("docs", "docs?", rf":\s*{_FILE}(?:\s*:?\s*{_QUOTE})?"),
        ("code", "code", rf":\s*{_FILE}(?:\s*:\s*`?([A-Za-z_][\w.]*))?"),
        ("knowledge", "knowledge", r"(?::\s*`?(P\d+))?"),
        ("asked", "asked", r"(?::\s*`?(S\d+))?"),
        ("no file", "code", ":"),
        ("no quote", "task", ""),
    )
)
_VALUE = re.compile(r"`([^`]+)`|\"([^\"]+)\"")
_INNER = re.compile(r"\"([^\"]+)\"|'([^']+)'")
_RAISED = re.compile(r"\b\w+(?:Error|Exception|Warning)\b")
#: a table without a source column: the source forms at the end of a row's last cell
_TAIL = re.compile(
    r"(?:^|;)\s*([`*]*(?:task|code|docs?|knowledge|asked)\b[`*\s]*:.*)$", re.I | re.S
)
_TEST = r"`({}/[^`\s:]+::\w+(?:::\w+)?)`"
_UNCHANGED = re.compile(r"\(unchanged\)", re.I)
_CHANGED = re.compile(r"\(changed\s*;\s*source\s*:\s*(.*)\)", re.I)
MIN_QUOTE = 6


@dataclass(frozen=True)
class Claim:
    where: str
    text: str
    source: str
    why: str = ""


def _flat(text: str) -> str:
    return " ".join(text.split()).casefold()


def _values(text: str) -> list[str]:
    found = _RAISED.findall(text)
    for code, quoted in _VALUE.findall(text):
        found += [a or b for a, b in _INNER.findall(code)] or [code or quoted]
    return list(dict.fromkeys(v for v in found if v.strip()))


class Sources:
    def __init__(self, cfg: Config, feature: str) -> None:
        self.cfg, self.feature = cfg, feature
        self.task = _flat(said.task_text(cfg, feature))
        self.known = {r.id for r in project_knowledge.read(cfg)}
        rows = knowledge.read(cfg, feature)
        self.answers = {r.id: r for r in knowledge.of(rows, ("answer",))}
        self.questions = {r.id for r in knowledge.of(rows, (QUESTION,))}
        self._index: dict[str, Any] | None = None
        self.adapter: LanguageAdapter | None = None
        try:
            self.adapter = get_adapter(cfg)
        except ConfigError:
            pass

    def _file(self, name: str) -> str:
        found = _source_files(self.cfg, name)
        return found[0].relative_to(self.cfg.root).as_posix() if found else ""

    def _defined(self, rel: str, symbol: str) -> bool:
        if self.adapter is None:
            text = _read(self.cfg.root / rel)
            return re.search(rf"(?<!\w){re.escape(symbol)}(?!\w)", text) is not None
        if self._index is None:
            self._index = repo_index.refresh(self.cfg, self.adapter)
        if any(at == rel for at, _ in repo_index.defined(self._index, symbol)):
            return True
        found = uses.find(self.cfg, self.adapter, symbol, rel)
        return bool(found.defined or found.read)

    def _one(self, kind: str, m: re.Match[str], text: str) -> str:
        if kind == "task":
            quote = _flat(m.group(1))
            path = f"{self.cfg.paths.specs}/{self.feature}/{said.TASK}"
            if not self.task:
                return f"no task text is kept ({path}: the user's messages)"
            if len(quote) < MIN_QUOTE:
                return f'"{m.group(1)}" is too short to be the task\'s words'
            return "" if quote in self.task else f'{path} does not hold "{m.group(1)}"'
        if kind in ("code", "code text", "docs"):
            rel = self._file(m.group(1))
            if kind == "docs":
                rel = m.group(1).replace("\\", "/").lstrip("./")
                rel = rel if (self.cfg.root / rel).is_file() else ""
            if not rel:
                return f"{m.group(1)} is no file of the repository"
            held = _flat(_read(self.cfg.root / rel))
            if kind == "code":
                symbol = (m.group(2) or "").rsplit(".", 1)[-1]
                if not symbol:
                    return f"it names no symbol of {rel} (`code: <file>:<symbol>`)"
                return "" if self._defined(rel, symbol) else f"{rel} has no `{symbol}`"
            if m.group(2):
                return "" if _flat(m.group(2)) in held else f'{rel} does not hold "{m.group(2)}"'
            values = [_flat(a or b) for a, b in _VALUE.findall(text)]
            if not values:
                return f"the row quotes no value (a name, a message) that {rel} could hold"
            return "" if any(v in held for v in values) else f"{rel} holds no value of the row"
        if kind == "knowledge":
            if not m.group(1):
                return "it names no record (`knowledge: P<n>`)"
            return "" if m.group(1) in self.known else f"no project knowledge record {m.group(1)}"
        if kind == "asked":
            if not m.group(1):
                return "it names no recorded answer (`asked: S<n>`)"
            if m.group(1) not in self.answers:
                if m.group(1) in self.questions:
                    return f"{m.group(1)} is an open question: no answer to it is recorded"
                return f"no answer {m.group(1)} is recorded"
            if self._said(m.group(1)) is None:
                return f"{m.group(1)} took the default (the spec as it was): it is no source"
            if self.answers[m.group(1)].data.get("decision") == text:
                return f"the row still says what {m.group(1)} was asked about"
            return ""
        if kind == "no file":
            return "it names no file (`code: <file>:<symbol>`)"
        return 'it quotes none of the task\'s words (`task: "<words>"`)'

    def _said(self, sid: str) -> str | None:
        """What the answer S<n> says (None: it took the default of a question on the spec)."""
        r = self.answers[sid]
        question = r.data.get("asked", "")
        if not question.startswith(f"[{WHO}]"):
            return f"{question} {r.text}"
        return None if defaults.takes_default(question, r.text) else r.text

    def why(self, source: str, text: str, decision: str = "") -> str:
        """Why the source of a decision does not hold ("" = every source it names does, and
        the task's words or the answers it names say every value of `decision`)."""
        rest, found = source, []
        said_by: dict[str, str] = {}  # "": a source that is only looked up (code, docs, ...)
        for kind, pattern in _FORMS:
            for m in pattern.finditer(rest):
                found.append(self._one(kind, m, text))
                name, words = "", ""
                if kind == "task":
                    name, words = "the quoted task text", m.group(1)
                elif kind == "asked" and not found[-1]:
                    name, words = m.group(1), self._said(m.group(1)) or ""
                said_by[name] = f"{said_by.get(name, '')} {_flat(words)}"
            rest = pattern.sub(" ", rest)
        if not found:
            return "no source" if source.strip("`* -—") else "no source given"
        bad = next((w for w in found if w), "")
        if bad or "" in said_by:
            return bad
        missing = [v for v in _values(decision) if _flat(v) not in " ".join(said_by.values())]
        names = " and ".join(said_by)
        return f"{names} does not say `{missing[0]}`, which the row states" if missing else ""


def _tables(cfg: Config, feature: str) -> list[tuple[str, Any, int | None, list[int]]]:
    out = []
    for file, section, starts, states in TABLES:
        for t in tables(_read(cfg.spec_dir(feature) / file)):
            if t.section.lower().startswith(section):
                decides = [i for i, x in enumerate(t.header) if x.lower().startswith(states)]
                out.append((file, t, t.column(*starts), decides if states else []))
    return out


def _cells(table: Any, row: list[str], col: int | None) -> list[str]:
    cells = [c for i, c in enumerate(row) if i != col and c.strip()]
    said_what = [c for i, c in enumerate(row) if i not in (col, table.column("id")) and c.strip()]
    return [] if not said_what or (len(cells) == 1 and _NONE_ROW.match(cells[0])) else cells


def column_problems(cfg: Config, feature: str) -> list[str]:
    return [
        NO_COLUMN.format(file=file, section=t.section, forms=FORMS)
        for file, t, col, _ in _tables(cfg, feature)
        if col is None and any(_cells(t, row, col) for row in t.rows)
    ]


def _rows(cfg: Config, feature: str) -> list[tuple[str, str, str, str]]:
    out = []
    for file, table, col, decides in _tables(cfg, feature):
        for full in table.rows:
            row, source = list(full), _cell(full, col)
            if col is None:  # the table itself is a problem; a source in the last cell counts
                last = max((i for i, c in enumerate(row) if c.strip()), default=-1)
                tail = _TAIL.search(row[last]) if last >= 0 else None
                if tail is None:
                    continue
                source, row[last] = tail.group(1), row[last][: tail.start()]
            cells = _cells(table, row, col)
            if cells:
                where = f"{file}, {table.section}, {cells[0].strip('`* ')}"
                decision = " | ".join(_cell(row, i) for i in decides if i != col)
                out.append((where, " | ".join(cells), source, decision))
    text = _read(cfg.spec_dir(feature) / "design.md")
    prose = " ".join(_section(text, "fix").split())
    in_table = any(t.section.lower().startswith("fix") for t in tables(text))
    if prose and not in_table and not _NONE_ROW.match(prose):
        out.append(("design.md, Fix", prose, "", ""))
    return out


def _tests(cfg: Config, feature: str) -> list[tuple[str, str, str, str]]:
    text = _section(_read(cfg.spec_dir(feature) / "requirements.md"), TESTS)
    folder = re.escape(cfg.paths.tests.replace("\\", "/").strip("/"))
    name = re.compile(_TEST.format(folder), re.I)
    out = []
    for line in text.replace("\\", "/").splitlines():
        m = name.search(line)
        if m and not _UNCHANGED.search(line, m.end()):
            said_so = _CHANGED.search(line, m.end())
            where = f"requirements.md, {TESTS}, {m.group(1)}"
            source = said_so.group(1) if said_so else ""
            out.append((where, "this existing test changes", source, ""))
    return out


def claims(cfg: Config, feature: str) -> list[Claim]:
    sources = Sources(cfg, feature)
    rows = [*_rows(cfg, feature), *_tests(cfg, feature)]
    return [
        Claim(where, text, src, sources.why(src, text, what)) for where, text, src, what in rows
    ]


def unverified(cfg: Config, feature: str) -> list[Claim]:
    return [c for c in claims(cfg, feature) if c.why]
