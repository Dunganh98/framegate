from __future__ import annotations

from framegate import gate_items, graph, knowledge, repo_index
from framegate.adapters.base import LanguageAdapter

JUDGES = ("TEST_REVIEW", "REVIEW", "TRIAGE", "DIAGNOSIS")
KINDS = (knowledge.DECISION, gate_items.ANSWER)
RECORDED = "## Recorded for this task (the user's answers and the decisions; they stand)"
USED = (
    "## Who uses the task's new names (framegate's index of the whole repository, by name; "
    "check a use the task changes the meaning of)"
)
MAX_RECORDS, MAX_NAMES, MAX_USERS = 20, 15, 6


def _some(found: list[str]) -> str:
    more = f" and {len(found) - MAX_USERS} more" if len(found) > MAX_USERS else ""
    return ", ".join(found[:MAX_USERS]) + more


def recorded(adapter: LanguageAdapter, feature: str) -> list[str]:
    rows = knowledge.of(knowledge.read(adapter.cfg, feature), KINDS)
    return [knowledge.line(r) for r in rows[-MAX_RECORDS:]]


def used(adapter: LanguageAdapter, feature: str) -> list[str]:
    names = graph.new_names(graph.read(adapter.cfg, feature))[:MAX_NAMES]
    if not names:
        return []
    index = repo_index.refresh(adapter.cfg, adapter)
    out = []
    for node in names:
        name = node.rsplit("::", 1)[-1]
        code = [u for u in repo_index.users(index, name, False) if u != node]
        tests = repo_index.users(index, name, True)
        if code or tests:
            parts = [f"used by {_some(code)}" if code else "no other code uses it"]
            parts += [f"tests: {_some(tests)}"] if tests else ["no test names it"]
            out.append(f"- `{node}`: " + "; ".join(parts))
    return out


def text(adapter: LanguageAdapter, feature: str, kind: str) -> str:
    out = ""
    found = recorded(adapter, feature)
    if found:
        out += "\n\n" + "\n".join([RECORDED, *found])
    found = used(adapter, feature) if kind in JUDGES else []
    if found:
        out += "\n\n" + "\n".join([USED, *found])
    return out
