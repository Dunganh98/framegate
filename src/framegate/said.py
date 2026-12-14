"""The user's own words: every chat message is kept (the user-prompt hook), and a task's
spec folder holds those of its conversation as task.md. A `task: "<quote>"` source is checked
against that file."""

from __future__ import annotations

import json
import os
import pathlib
import re
from typing import Any

from framegate.config import Config
from framegate.state import read_phase

FILE = "said.jsonl"
TASK = "task.md"
KEEP = 200
CHAT_ENV = "CLAUDECODE"
#: in out/<task>/: the task's first spec check ran, task.md takes no later message
CLOSED = "task_closed"
_TAG = re.compile(r"<([a-z][\w-]*)[\s>]")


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


def by_harness(data: dict[str, Any]) -> bool:
    prompt = str(data.get("prompt") or "").strip()
    tag = _TAG.match(prompt)
    return tag is not None and ("-" in tag.group(1) or prompt.endswith(f"</{tag.group(1)}>"))


def record(cfg: Config, data: dict[str, Any]) -> None:
    prompt = "\n".join(str(data.get("prompt") or "").strip().splitlines())
    if prompt and not prompt.startswith("/") and not by_harness(data):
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
    closed = (cfg.feature_out(feature) / CLOSED).is_file()
    new = [str(r["prompt"]) for r in mine if str(r.get("prompt") or "") not in text and not closed]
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


def close(cfg: Config, feature: str) -> None:
    if os.environ.get(CHAT_ENV, "").strip() and task_path(cfg, feature).parent.is_dir():
        cfg.feature_out(feature).mkdir(parents=True, exist_ok=True)
        (cfg.feature_out(feature) / CLOSED).touch()
