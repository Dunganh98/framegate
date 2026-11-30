from __future__ import annotations

import collections
import datetime
import json
from typing import Any

from framegate.config import Config

#: {out}/<feature>/FILE: one JSON row per tool call of every agent run of the task
FILE = "tool_calls.jsonl"
INPUT_KEYS = ("command", "file_path", "notebook_path", "url")
TOP_TOOLS = 4


def input_text(inp: Any, limit: int = 300) -> str:
    if isinstance(inp, dict):
        named = (str(inp[k]) for k in INPUT_KEYS if k in inp)
        text = next(named, json.dumps(inp, ensure_ascii=False))
    else:
        text = "" if inp is None else str(inp)
    return text if len(text) <= limit else text[:limit] + "..."


def summarize_denials(raw: Any, limit: int = 300) -> list[dict[str, str]]:
    return [
        {"tool": str(d.get("tool_name", "?")), "input": input_text(d.get("tool_input"), limit)}
        for d in (raw if isinstance(raw, list) else [])
        if isinstance(d, dict)
    ]


def _blocks(msg: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    message = msg.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict) and b.get("type") == kind]


def from_stream(stdout: str) -> list[dict[str, Any]]:
    calls: dict[str, dict[str, Any]] = {}
    for line in stdout.splitlines():
        if not line.lstrip().startswith("{"):
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        if msg.get("type") == "assistant":
            for b in _blocks(msg, "tool_use"):
                if b.get("name"):
                    key = str(b.get("id") or f"#{len(calls)}")
                    text = input_text(b.get("input"))
                    calls[key] = {"tool": str(b["name"]), "input": text, "error": False}
        elif msg.get("type") == "user":
            for b in _blocks(msg, "tool_result"):
                call = calls.get(str(b.get("tool_use_id")))
                if call is not None:
                    call["error"] = bool(b.get("is_error"))
    return list(calls.values())


def record(cfg: Config, feature: str, stdout: str, **where: Any) -> dict[str, Any]:
    calls = from_stream(stdout)
    if not calls:
        return {}
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    rows = [json.dumps({"ts": ts, **where, **c}, ensure_ascii=False) for c in calls]
    path = cfg.feature_out(feature) / FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(rows) + "\n")
    except OSError:
        pass
    counts = collections.Counter(c["tool"] for c in calls)
    failed = sum(1 for c in calls if c["error"])
    return {"tools": dict(counts.most_common()), "tool_errors": failed}


def retro_section(events: list[dict[str, Any]]) -> list[str]:
    found = lines(events)
    return ["", "## Tool calls (context)", "", *found] if found else []


def lines(events: list[dict[str, Any]]) -> list[str]:
    per_phase: dict[str, collections.Counter[str]] = {}
    failed: collections.Counter[str] = collections.Counter()
    for e in events:
        if e.get("kind") == "agent_run" and e.get("tools"):
            phase = str(e.get("phase") or "?")
            per_phase.setdefault(phase, collections.Counter()).update(e["tools"])
            failed[phase] += int(e.get("tool_errors") or 0)
    if not per_phase:
        return []
    total = sum(sum(c.values()) for c in per_phase.values())
    out = [f"Tool calls: {total} ({sum(failed.values())} failed)"]
    for phase, counts in per_phase.items():
        top = ", ".join(f"{tool} {n}" for tool, n in counts.most_common(TOP_TOOLS))
        out.append(f"  {phase}: {sum(counts.values())} ({failed[phase]} failed); {top}")
    return out
