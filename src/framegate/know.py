from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from typing import Any

from framegate import graph, knowledge, project_knowledge, repo_index
from framegate.adapters import get_adapter
from framegate.adapters.base import with_powershell
from framegate.config import Config

ENV = "FRAMEGATE_FEATURE"
RULES = ["Bash(framegate know)", "Bash(framegate know *)"]
FIRST = (
    "Look up first what framegate already knows, with the shell command `framegate know`: "
    "alone it lists this task's requirements, steps, answers and decisions and what the "
    "project learned in earlier tasks; `framegate know <name>` (a spec ID, a symbol, a file "
    "or a library) prints what is recorded on it, where it is defined and what uses it. Read "
    "files for what it does not answer."
)
KEPT = (knowledge.DECISION, "answer")
NO_RECORDS = "Nothing recorded yet."

PREFIXES = {knowledge.REQ, knowledge.STEP, knowledge.TEST, knowledge.CODE} | {
    knowledge.FILE_OF,
    knowledge.DEP,
}
NOT_INDEXED = "The repo index holds no file: this project's language is not indexed."
NOTHING = "Nothing known about {query}."


def _block(title: str, found: list[str]) -> list[str]:
    return [f"{title} ({len(found)}):", *(f"- {x}" for x in found)] if found else []


def _file(rel: str, entry: dict[str, Any]) -> list[str]:
    names = [f"{s['name']} (line {s['line']})" for s in entry["symbols"]]
    imports = ", ".join(entry["imports"]) or "nothing"
    return [f"{rel} imports: {imports}", *_block(f"{rel} defines", names)]


def index_lines(index: repo_index.Index, query: str) -> list[str]:
    name = query.rsplit("::", 1)[-1]
    out: list[str] = []
    found = [
        f"{rel}:{s['line']}: {s['signature'] or s['name']}"
        for rel, s in repo_index.defined(index, name)
        if query == name or rel == query.rsplit("::", 1)[0]
    ]
    out += _block("Defined", found)
    if found:
        out += _block("Used by", repo_index.users(index, name, tests=False))
        out += _block("Tests that name it", repo_index.users(index, name, tests=True))
    for rel, entry in index.get("files", {}).items():
        out += _file(rel, entry) if rel == query else []
    module = query.lower().replace("_", "-")
    where = index.get("declared", {}).get(module)
    using = repo_index.importers(index, query)
    if where or (using and not found):
        out.append(f"Dependency {query}: {f'declared in {where}' if where else 'not declared'}")
        out += _block("Imported by", using)
    return out


def tools(rules: Sequence[str]) -> list[str]:
    return [*rules, *(r for r in with_powershell(RULES) if r not in rules)]


def task_rows(cfg: Config, feature: str) -> list[knowledge.Record]:
    rows = knowledge.read(cfg, feature)
    if knowledge.of(rows, [knowledge.SPEC]):
        return rows
    return [*graph.stated(cfg, feature), *rows]


def _about(rows: list[knowledge.Record], query: str) -> list[knowledge.Record]:
    q = query.lower()
    named = graph.word(q)
    return [
        r
        for r in rows
        if any(q in s.lower() for s in r.subjects) or named.search(f"{r.aspect} {r.text}".lower())
    ]


def overview(cfg: Config, feature: str) -> list[str]:
    rows = task_rows(cfg, feature) if feature else []
    stated = [r for r in knowledge.of(rows, [knowledge.SPEC]) if r.aspect == knowledge.IS]
    out = _block(f"Requirements and steps of {feature}", [knowledge.line(r)[2:] for r in stated])
    kept = knowledge.of(rows, KEPT)
    out += _block(f"Answers and decisions of {feature}", [knowledge.line(r)[2:] for r in kept])
    learned = [project_knowledge.line(r)[2:] for r in project_knowledge.given(cfg)]
    return out + _block("Project knowledge", learned) or [NO_RECORDS]


def lines(cfg: Config, query: str, feature: str = "") -> list[str]:
    if not query:
        return overview(cfg, feature)
    prefix, rest = knowledge.split(query)
    bare = rest if prefix in PREFIXES and rest else query
    rows = _about(task_rows(cfg, feature), bare) if feature else []
    out = _block(f"Records of {feature}", [knowledge.line(r)[2:] for r in rows])
    learned = _about(project_knowledge.given(cfg), bare)
    out += _block("Project knowledge", [project_knowledge.line(r)[2:] for r in learned])
    index = repo_index.refresh(cfg, get_adapter(cfg))
    out += index_lines(index, bare)
    if not out:
        out = [NOTHING.format(query=query)] if index["files"] else [NOT_INDEXED]
    return out


def run(cfg: Config, args: Any, echo: Callable[[str], None] = print) -> int:
    for text in lines(cfg, args.subject, args.feature or os.environ.get(ENV, "")):
        echo(text)
    return 0
