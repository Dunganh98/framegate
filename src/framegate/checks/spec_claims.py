"""Every decision a spec states that a caller or stored data can observe names where it comes
from, and the source is looked up: the task's words in task.md, a symbol or a quoted text in
a source file, a value in a doc, a project knowledge record, a recorded answer. A decision
whose source does not hold is a claim with a `why` (spec_questions asks the user)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from framegate import knowledge, project_knowledge, repo_index, said, uses
from framegate.adapters import get_adapter
from framegate.adapters.base import LanguageAdapter
from framegate.checks.named_tests import SECTION as TESTS
from framegate.checks.spec_lint import _NONE_ROW, _read, _section, _source_files, tables
from framegate.config import Config, ConfigError

FORMS = (
    '`task: "<the task\'s words>"`, `code: <file>:<symbol>`, `docs: <file>`, '
    "`knowledge: P<n>` or `asked: S<n>`"
)
#: spec file, start of the section's title, start of the source column's title
TABLES = (
    ("design.md", "public interfaces", ("shape", "source")),
    ("design.md", "error handling", ("source",)),
    ("design.md", "command-line surface", ("source",)),
    ("design.md", "fix", ("source",)),
    ("requirements.md", "edge cases", ("source",)),
    ("requirements.md", "reproduction", ("source",)),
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


class Sources:
    def __init__(self, cfg: Config, feature: str) -> None:
        self.cfg, self.feature = cfg, feature
        self.task = _flat(said.task_text(cfg, feature))
        self.known = {r.id for r in project_knowledge.read(cfg)}
        rows = knowledge.of(knowledge.read(cfg, feature), ("answer",))
        self.answered = {r.id for r in rows}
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
            return "" if m.group(1) in self.answered else f"no answer {m.group(1)} is recorded"
        if kind == "no file":
            return "it names no file (`code: <file>:<symbol>`)"
        return 'it quotes none of the task\'s words (`task: "<words>"`)'

    def why(self, source: str, text: str) -> str:
        """Why the source of a decision does not hold ("" = every source it names does)."""
        rest, found = source, []
        for kind, pattern in _FORMS:
            for m in pattern.finditer(rest):
                found.append(self._one(kind, m, text))
            rest = pattern.sub(" ", rest)
        if not found:
            return "no source" if source.strip("`* -—") else "no source given"
        return next((w for w in found if w), "")


def _rows(cfg: Config, feature: str) -> list[tuple[str, str, str]]:
    out = []
    for file, section, starts in TABLES:
        text = _read(cfg.spec_dir(feature) / file)
        here = [t for t in tables(text) if t.section.lower().startswith(section)]
        for table in here:
            col, ids = table.column(*starts), table.column("id")
            for row in table.rows:
                cells = [c for i, c in enumerate(row) if i != col and c.strip()]
                said_what = [c for i, c in enumerate(row) if i not in (col, ids) and c.strip()]
                if not said_what or (len(cells) == 1 and _NONE_ROW.match(cells[0])):
                    continue
                label = cells[0].strip("`* ")
                source = row[col] if col is not None and col < len(row) else ""
                out.append((f"{file}, {table.section}, {label}", " | ".join(cells), source))
        prose = " ".join(_section(text, section).split()) if section == "fix" else ""
        if prose and not here and not _NONE_ROW.match(prose):
            out.append((f"{file}, Fix", prose, ""))
    return out


def _tests(cfg: Config, feature: str) -> list[tuple[str, str, str]]:
    text = _section(_read(cfg.spec_dir(feature) / "requirements.md"), TESTS)
    folder = re.escape(cfg.paths.tests.replace("\\", "/").strip("/"))
    name = re.compile(_TEST.format(folder), re.I)
    out = []
    for line in text.replace("\\", "/").splitlines():
        m = name.search(line)
        if m and not _UNCHANGED.search(line, m.end()):
            said_so = _CHANGED.search(line, m.end())
            where = f"requirements.md, {TESTS}, {m.group(1)}"
            out.append((where, "this existing test changes", said_so.group(1) if said_so else ""))
    return out


def claims(cfg: Config, feature: str) -> list[Claim]:
    sources = Sources(cfg, feature)
    rows = [*_rows(cfg, feature), *_tests(cfg, feature)]
    return [Claim(where, text, source, sources.why(source, text)) for where, text, source in rows]


def unverified(cfg: Config, feature: str) -> list[Claim]:
    return [c for c in claims(cfg, feature) if c.why]
