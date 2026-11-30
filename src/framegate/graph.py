from __future__ import annotations

import json
import re
from typing import Any

from framegate import task_base
from framegate.adapters.base import LanguageAdapter, changed_lines
from framegate.checks.frame_diff import approved_tag, changed_src_files
from framegate.checks.steps_log import spec_rows
from framegate.specs import feature_ids, plan_steps
from framegate.state import GitError, git, tag_exists

FILE = "graph.json"
REQUIREMENT, TEST, STEP, CODE = "requirement", "test", "step", "code"
PROVES, COVERS, NAMES, USES = "proves", "covers", "names", "uses"
MAX_TEXT = 200

Graph = dict[str, list[dict[str, str]]]


def _edge(src: str, dst: str, kind: str) -> dict[str, str]:
    return {"from": src, "to": dst, "kind": kind}


def _base(adapter: LanguageAdapter, feature: str) -> str | None:
    tags = (f"spec-approved/{feature}", approved_tag(feature))
    marker = next((t for t in tags if tag_exists(adapter.cfg, t)), None)
    return task_base.task_base(adapter, marker)


def word(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")


def _at(adapter: LanguageAdapter, base: str, rel: str) -> str:
    try:
        return git(adapter.cfg, "show", f"{base}:{rel}")
    except GitError:
        return ""


def new_names(graph: Graph) -> list[str]:
    return [n["id"] for n in graph["nodes"] if n.get("new")]


def _same_test(tagged: str, reaching: str) -> bool:
    file, _, name = tagged.partition("::")
    parts = reaching.split("::")
    return parts[0] == file and name in parts[1:]


def _bodies(adapter: LanguageAdapter, symbols: list[tuple[str, str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for rel, name in symbols:
        try:
            lines = (adapter.cfg.root / rel).read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError):
            continue
        body = adapter.function_body_lines(rel, name)
        out[f"{rel}::{name}"] = "\n".join(lines[n - 1] for n in sorted(body) if n <= len(lines))
    return out


def _code(adapter: LanguageAdapter, feature: str, tests: list[str]) -> Graph:
    cfg = adapter.cfg
    base = _base(adapter, feature)
    if not base:
        return {"nodes": [], "edges": []}
    symbols = [
        (rel, name)
        for rel in changed_src_files(adapter, base)
        for name in adapter.changed_symbols(rel, changed_lines(cfg, base, rel))
    ]
    before = {rel: _at(adapter, base, rel) for rel, _ in symbols}
    nodes = [
        {
            "id": f"{rel}::{name}",
            "kind": CODE,
            "new": "" if word(name).search(before[rel]) else "yes",
        }
        for rel, name in symbols
    ]
    edges = []
    for rel, name in symbols:
        reaching = adapter.tests_reaching([name])
        hit = [t for t in tests if any(_same_test(t, r) for r in reaching)]
        edges += [_edge(t, f"{rel}::{name}", NAMES) for t in hit]
    bodies = _bodies(adapter, symbols)
    for rel, name in symbols:
        named = word(name)
        callers = [s for s, text in bodies.items() if s != f"{rel}::{name}" and named.search(text)]
        edges += [_edge(s, f"{rel}::{name}", USES) for s in callers]
    return {"nodes": nodes, "edges": edges}


def build(adapter: LanguageAdapter, feature: str) -> Graph:
    cfg = adapter.cfg
    spec = cfg.spec_dir(feature) / "requirements.md"
    rows = spec_rows(cfg, spec.read_text(encoding="utf-8")) if spec.is_file() else {}
    ids = sorted(feature_ids(cfg, feature))
    tagged = adapter.collect_req_tags()
    tests = sorted({t for i in ids for t in tagged.get(i, [])})
    nodes = [{"id": i, "kind": REQUIREMENT, "text": rows.get(i, "")[:MAX_TEXT]} for i in ids]
    nodes += [{"id": t, "kind": TEST} for t in tests]
    edges = [_edge(t, i, PROVES) for i in ids for t in tagged.get(i, [])]
    for step in plan_steps(cfg, feature):
        nodes.append({"id": f"step {step.num}", "kind": STEP, "text": step.title})
        edges += [_edge(f"step {step.num}", i, COVERS) for i in step.reqs if i in ids]
    code = _code(adapter, feature, tests)
    return {"nodes": nodes + code["nodes"], "edges": edges + code["edges"]}


def write(adapter: LanguageAdapter, feature: str) -> Graph:
    graph = build(adapter, feature)
    path = adapter.cfg.feature_out(feature) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(graph, indent=1) + "\n", encoding="utf-8")
    return graph


def read(cfg: Any, feature: str) -> Graph:
    path = cfg.feature_out(feature) / FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"nodes": [], "edges": []}


def _ids(graph: Graph, kind: str) -> list[str]:
    return [n["id"] for n in graph["nodes"] if n["kind"] == kind]


def _targets(graph: Graph, kind: str) -> set[str]:
    return {e["to"] for e in graph["edges"] if e["kind"] == kind}


def untested(graph: Graph) -> list[str]:
    proven = _targets(graph, PROVES)
    return [i for i in _ids(graph, REQUIREMENT) if i not in proven]


def unreached(graph: Graph) -> list[str]:
    reached = _targets(graph, NAMES)
    uses = [(e["from"], e["to"]) for e in graph["edges"] if e["kind"] == USES]
    while True:
        more = {dst for src, dst in uses if src in reached} - reached
        if not more:
            break
        reached |= more
    return [c for c in _ids(graph, CODE) if c not in reached]
