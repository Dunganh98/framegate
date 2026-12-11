from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import asdict, replace

from framegate import defaults, knowledge
from framegate.checks.frame_diff import knowledge_tag
from framegate.config import CONFIG_FILE, Config
from framegate.retro import knowledge_items
from framegate.state import git, log_event, set_marker

FILE = "knowledge.jsonl"
ALL, SETUP, NONE = "all", "setup", "none"
MODES = (ALL, SETUP, NONE)
ENV = "FRAMEGATE_LEARNED"
RETRO, ANSWER = "retro", "answer"
KEPT = (knowledge.DECISION, "answer")
HEAD = "## Learned in earlier tasks ({rel}; the human kept each one)"
MAX_LINES = 60
NOTHING = "Nothing to keep: no retro fact, no answer."
_K = re.compile(r"^K?(\d+)$", re.I)


def rel(cfg: Config) -> str:
    folder = cfg.knowledge.rpartition("/")[0]
    return f"{folder}/{FILE}" if folder else FILE


def mode(cfg: Config) -> str:
    said = os.environ.get(ENV, "").strip().lower()
    if not said:
        try:
            data = tomllib.loads((cfg.root / CONFIG_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        said = str(data.get("project", {}).get("learned", ALL)).strip().lower()
    if said not in MODES:
        raise ValueError(f"[project] learned (or {ENV}) must be one of {', '.join(MODES)}")
    return said


def read(cfg: Config) -> list[knowledge.Record]:
    try:
        lines = (cfg.root / rel(cfg)).read_text(encoding="utf-8").splitlines()
        return [knowledge.Record(**json.loads(x)) for x in lines if x.strip()]
    except (OSError, ValueError, TypeError):
        return []


def given(cfg: Config) -> list[knowledge.Record]:
    how = mode(cfg)
    if how == NONE:
        return []
    return [r for r in read(cfg) if how == ALL or r.data.get("origin") == SETUP]


def line(r: knowledge.Record) -> str:
    asked = defaults.gist(r.data.get("asked", ""))
    what = f"asked: {asked} Answer: {r.text}" if asked else r.text
    head = f"[{r.aspect}] " if r.aspect else ""
    task = r.data.get("task", "")
    return f"- {r.id} {head}{what}" + (f" ({task})" if task else "")


def text(cfg: Config, max_lines: int) -> str:
    if mode(cfg) == NONE:
        return ""
    path = cfg.root / cfg.knowledge
    lines = path.read_text(encoding="utf-8").strip().splitlines() if path.is_file() else []
    if len(lines) > max_lines:
        lines = [*lines[:max_lines], f"... (cut at {max_lines} lines; the rest: {cfg.knowledge})"]
    rows = given(cfg)
    if rows:
        shown = [line(r) for r in rows[-MAX_LINES:]]
        lines += ["", HEAD.format(rel=rel(cfg)), *shown]
    return "\n".join(lines).strip()


def keepable(cfg: Config, feature: str) -> list[knowledge.Record]:
    rows = knowledge.of(knowledge.read(cfg, feature), KEPT)
    return [r for r in rows if r.kind != knowledge.DECISION or r.source == "answer"]


def listing(cfg: Config, feature: str, proposals: str) -> list[str]:
    out = [f"- K{n} [{section}] {fact}" for n, section, fact in knowledge_items(proposals)]
    return out + [knowledge.line(r) for r in keepable(cfg, feature)]


def _picked(cfg: Config, feature: str, picks: list[str], proposals: str) -> list[knowledge.Record]:
    wanted = [p.strip() for x in picks for p in x.split(",") if p.strip()]
    facts = {n: (section, fact) for n, section, fact in knowledge_items(proposals)}
    task = {r.id.lower(): r for r in keepable(cfg, feature)}
    out: list[knowledge.Record] = []
    unknown = []
    for p in wanted:
        k = _K.match(p)
        if p.lower() == ALL:
            out += [_fact(n, *facts[n], feature) for n in facts]
        elif p.lower() in task:
            r = task[p.lower()]
            data = {**r.data, "origin": ANSWER, "task": feature, "was": r.id}
            out.append(replace(r, data=data))
        elif k and int(k.group(1)) in facts:
            out.append(_fact(int(k.group(1)), *facts[int(k.group(1))], feature))
        else:
            unknown.append(p)
    if unknown or not out:
        have = ", ".join([*(f"K{n}" for n in facts), *(r.id for r in task.values())]) or "nothing"
        raise ValueError(
            f"Pick from {have} (or all: every K); unknown: {', '.join(unknown) or '-'}"
        )
    return out


def _fact(n: int, section: str, fact: str, feature: str) -> knowledge.Record:
    data = {"origin": RETRO, "task": feature, "was": f"K{n}"}
    return knowledge.Record(knowledge.REPO, [], section, fact, "task", data=data)


def add(cfg: Config, rows: list[knowledge.Record]) -> list[knowledge.Record]:
    old = read(cfg)
    have = {(tuple(r.subjects), r.aspect, r.text) for r in old}
    new: list[knowledge.Record] = []
    for r in rows:
        key = (tuple(r.subjects), r.aspect, r.text)
        if key not in have:
            have.add(key)
            new.append(replace(r, id=f"P{len(old) + len(new) + 1}"))
    path = cfg.root / rel(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(asdict(r)) + "\n" for r in [*old, *new])
    path.write_text(body, encoding="utf-8", newline="\n")
    return new


def learn(cfg: Config, feature: str, picks: list[str]) -> str:
    prop = cfg.feature_out(feature) / "retro_proposals.md"
    proposals = prop.read_text(encoding="utf-8") if prop.is_file() else ""
    if not picks:
        found = listing(cfg, feature, proposals)
        head = f"To keep as project knowledge (framegate learn {feature} <id> ...):"
        return "\n".join([head, *found]) if found else NOTHING
    chosen = _picked(cfg, feature, picks, proposals)
    new = add(cfg, chosen)
    names = ", ".join(r.data["was"] for r in chosen)
    if new:
        git(cfg, "add", "--", rel(cfg))
        git(cfg, "commit", "-q", "-m", f"{feature}: project knowledge ({names})", "--", rel(cfg))
        set_marker(cfg, knowledge_tag(feature))
    items = [[r.data["was"], r.aspect, r.text] for r in chosen]
    log_event(cfg, feature, "knowledge_added", items=items)
    return f"Added {names} to {rel(cfg)} (committed, tagged {knowledge_tag(feature)})."
