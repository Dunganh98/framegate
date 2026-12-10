from __future__ import annotations

from collections.abc import Callable
from typing import Any

from framegate import knowledge, repo_index
from framegate.adapters import get_adapter
from framegate.config import Config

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


def lines(cfg: Config, query: str, feature: str = "") -> list[str]:
    prefix, rest = knowledge.split(query)
    bare = rest if prefix in PREFIXES and rest else query
    rows = knowledge.about(knowledge.read(cfg, feature), bare) if feature else []
    out = _block(f"Records of {feature}", [knowledge.line(r)[2:] for r in rows])
    index = repo_index.refresh(cfg, get_adapter(cfg))
    out += index_lines(index, bare)
    if not out:
        out = [NOTHING.format(query=query)] if index["files"] else [NOT_INDEXED]
    return out


def run(cfg: Config, args: Any, echo: Callable[[str], None] = print) -> int:
    for text in lines(cfg, args.subject, args.feature):
        echo(text)
    return 0
