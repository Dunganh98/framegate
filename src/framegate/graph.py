from __future__ import annotations

import re
from typing import Any

from framegate import knowledge, task_base
from framegate.adapters.base import LanguageAdapter, changed_lines
from framegate.checks.frame_diff import approved_tag, changed_src_files
from framegate.checks.steps_log import spec_rows
from framegate.specs import feature_ids, plan_steps
from framegate.state import GitError, git, tag_exists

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


def _stated(cfg: Any, feature: str) -> tuple[Graph, Graph]:
    spec = cfg.spec_dir(feature) / "requirements.md"
    rows = spec_rows(cfg, spec.read_text(encoding="utf-8")) if spec.is_file() else {}
    ids = sorted(feature_ids(cfg, feature))
    reqs = [{"id": i, "kind": REQUIREMENT, "text": rows.get(i, "")[:MAX_TEXT]} for i in ids]
    steps: Graph = {"nodes": [], "edges": []}
    for step in plan_steps(cfg, feature):
        steps["nodes"].append({"id": f"step {step.num}", "kind": STEP, "text": step.title})
        steps["edges"] += [_edge(f"step {step.num}", i, COVERS) for i in step.reqs if i in ids]
    return {"nodes": reqs, "edges": []}, steps


def build(adapter: LanguageAdapter, feature: str) -> Graph:
    reqs, steps = _stated(adapter.cfg, feature)
    ids = [n["id"] for n in reqs["nodes"]]
    tagged = adapter.collect_req_tags()
    tests = sorted({t for i in ids for t in tagged.get(i, [])})
    nodes = reqs["nodes"] + [{"id": t, "kind": TEST} for t in tests]
    edges = [_edge(t, i, PROVES) for i in ids for t in tagged.get(i, [])]
    code = _code(adapter, feature, tests)
    return {
        "nodes": nodes + steps["nodes"] + code["nodes"],
        "edges": edges + steps["edges"] + code["edges"],
    }


PREFIX = {
    REQUIREMENT: knowledge.REQ,
    TEST: knowledge.TEST,
    STEP: knowledge.STEP,
    CODE: knowledge.CODE,
}
KINDS = (knowledge.SPEC, knowledge.REPO)


def _subject(node: dict[str, str]) -> str:
    return knowledge.subject(PREFIX[node["kind"]], node["id"].removeprefix("step "))


def records(graph: Graph) -> list[knowledge.Record]:
    subjects = {n["id"]: _subject(n) for n in graph["nodes"]}
    out = []
    for n in graph["nodes"]:
        stated = n["kind"] in (REQUIREMENT, STEP)
        out.append(
            knowledge.Record(
                knowledge.SPEC if stated else knowledge.REPO,
                [subjects[n["id"]]],
                knowledge.IS,
                n.get("text", ""),
                "task" if stated else "code",
                data={"new": n["new"]} if "new" in n else {},
            )
        )
    for e in graph["edges"]:
        stated = e["kind"] == COVERS
        kind, source = (knowledge.SPEC, "task") if stated else (knowledge.REPO, "code")
        out.append(
            knowledge.Record(
                kind, [subjects[e["from"]], subjects[e["to"]]], e["kind"], source=source
            )
        )
    return out


def stated(cfg: Any, feature: str) -> list[knowledge.Record]:
    reqs, steps = _stated(cfg, feature)
    return records({"nodes": reqs["nodes"] + steps["nodes"], "edges": steps["edges"]})


def _node(row: knowledge.Record) -> dict[str, str]:
    prefix, name = knowledge.split(row.subjects[0])
    kind = next(k for k, p in PREFIX.items() if p == prefix)
    node = {"id": f"step {name}" if kind == STEP else name, "kind": kind}
    if kind in (REQUIREMENT, STEP):
        node["text"] = row.text
    return {**node, **row.data}


def from_records(rows: list[knowledge.Record]) -> Graph:
    graph: Graph = {"nodes": [], "edges": []}
    for row in knowledge.of(rows, KINDS):
        ends = [_node(knowledge.Record(row.kind, [s]))["id"] for s in row.subjects]
        if row.aspect == knowledge.IS:
            graph["nodes"].append(_node(row))
        else:
            graph["edges"].append(_edge(ends[0], ends[1], row.aspect))
    return graph


def write(adapter: LanguageAdapter, feature: str) -> Graph:
    graph = build(adapter, feature)
    knowledge.replace(adapter.cfg, feature, KINDS, records(graph))
    return graph


def read(cfg: Any, feature: str) -> Graph:
    return from_records(knowledge.read(cfg, feature))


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
