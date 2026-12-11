from __future__ import annotations

import pathlib
import sys

from framegate import answered, repo_index
from framegate.adapters.base import LanguageAdapter
from framegate.checks import plan_rewords
from framegate.state import GitError, git, read_events

WHO = "dependency"
ASK = (
    " A: leave it: the dependency file stays as it is (default) / B: add it to the dependency file."
)
SKIP = frozenset({"__future__", *sys.stdlib_module_names})


def _norm(name: str) -> str:
    return name.lower().replace("_", "-")


def _own(index: repo_index.Index) -> set[str]:
    found: set[str] = set()
    for rel in index.get("files", {}):
        path = pathlib.PurePosixPath(rel)
        found |= {*path.parts[:-1], path.stem}
    return found


def _before(adapter: LanguageAdapter, base: str, rel: str) -> set[str]:
    parser = repo_index.PARSERS.get(pathlib.PurePosixPath(rel).suffix)
    try:
        parsed = parser(git(adapter.cfg, "show", f"{base}:{rel}")) if parser else None
    except GitError:
        parsed = None
    return set((parsed or {}).get("imports", []))


def found(adapter: LanguageAdapter, feature: str) -> dict[str, list[str]]:
    base = plan_rewords.base_ref(adapter.cfg, feature)
    changed = adapter.changed_since(base) if base else None
    index = repo_index.refresh(adapter.cfg, adapter)
    files, declared = index.get("files", {}), index.get("declared", {})
    if not base or not changed or not declared:
        return {}
    known = {_norm(d) for d in declared}
    rest = {m for rel, e in files.items() if rel not in changed for m in e["imports"]}
    own = _own(index)
    out: dict[str, list[str]] = {}
    for rel in sorted(changed & set(files)):
        new = set(files[rel]["imports"]) - _before(adapter, base, rel) - SKIP - own - rest
        for module in sorted(new):
            name = _norm(module)
            if not any(name in d or d in name for d in known):
                out.setdefault(module, []).append(rel)
    return out


def question(module: str, files: list[str], where: str) -> str:
    return (
        f"The task's code imports `{module}` ({', '.join(files)}); nothing imported it before "
        f"and {where} does not declare it.{ASK}"
    )


def ask(adapter: LanguageAdapter, feature: str, open_now: list[str]) -> list[str]:
    cfg = adapter.cfg
    missing = found(adapter, feature)
    if not missing:
        return []
    index = repo_index.refresh(cfg, adapter)
    where = " / ".join(sorted(set(index.get("declared", {}).values()))) or "the dependency file"
    done = answered.answers(read_events(cfg, feature))
    asked = [f"[{WHO}] {question(m, files, where)}" for m, files in missing.items()]
    new = [q for q in asked if q not in open_now and answered.key(q) not in done]
    if new:
        with open(cfg.feature_out(feature) / "open_questions.md", "a", encoding="utf-8") as fh:
            fh.writelines(f"- {q}\n" for q in new)
    return new
