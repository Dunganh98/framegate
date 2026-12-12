"""The user's own words: every chat message is kept (the user-prompt hook), and a task's
spec folder holds those of its conversation as task.md. A `task: "<quote>"` source is checked
against that file."""

from __future__ import annotations

import json
import os
import pathlib
from typing import Any

from framegate.config import Config
from framegate.state import read_phase

FILE = "said.jsonl"
TASK = "task.md"
KEEP = 200
CHAT_ENV = "CLAUDECODE"


def _path(cfg: Config) -> pathlib.Path:
    return cfg.out_dir / FILE


def _read(cfg: Config) -> list[dict[str, Any]]:
    try:
        lines = _path(cfg).read_text(encoding="utf-8").splitlines()
        rows = [json.loads(x) for x in lines if x.strip()]
    except (OSError, ValueError):
        return []
    return [r for r in rows if isinstance(r, dict)]


def _write(cfg: Config, rows: list[dict[str, Any]]) -> None:
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r) + "\n" for r in rows[-KEEP:])
    _path(cfg).write_text(text, encoding="utf-8", newline="\n")


def record(cfg: Config, data: dict[str, Any]) -> None:
    prompt = "\n".join(str(data.get("prompt") or "").strip().splitlines())
    if prompt and not prompt.startswith("/"):
        row = {"session": str(data.get("session_id") or ""), "prompt": prompt}
        _write(cfg, [*_read(cfg), row])


def task_path(cfg: Config, feature: str) -> pathlib.Path:
    return cfg.spec_dir(feature) / TASK


def sync(cfg: Config, feature: str) -> None:
    rows = _read(cfg)
    path = task_path(cfg, feature)
    if not rows or not path.parent.is_dir() or not os.environ.get(CHAT_ENV, "").strip():
        return
    if read_phase(cfg) != "SPEC":
        return
    session = rows[-1].get("session")
    mine = [r for r in rows if r.get("session") == session and r.get("task") in (None, feature)]
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    new = [str(r["prompt"]) for r in mine if str(r.get("prompt") or "") not in text]
    if new:
        body = "\n\n".join(x for x in (text.strip(), *dict.fromkeys(new)) if x)
        path.write_text(body + "\n", encoding="utf-8", newline="\n")
    if any(r.get("task") is None for r in mine):
        for r in mine:
            r["task"] = feature
        _write(cfg, rows)


def task_text(cfg: Config, feature: str) -> str:
    sync(cfg, feature)
    path = task_path(cfg, feature)
    return path.read_text(encoding="utf-8") if path.is_file() else ""
