from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re

from framegate import said
from framegate.config import Config, ConfigError, load_config
from framegate.hooks import find_root_fast, in_agent_run, parse_input

CHAT_ENV = said.CHAT_ENV
#: beside the spec's files in the marker: the questions framegate wrote on the spec
QUESTIONS = "?questions"


def marker(cfg: Config) -> pathlib.Path:
    return cfg.out_dir / "seen_specs.json"


def spec_hashes(spec_dir: pathlib.Path) -> dict[str, str]:
    return {
        p.relative_to(spec_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(spec_dir.rglob("*"))
        if p.is_file() and p.name != said.TASK
    }


def _questions(cfg: Config, feature: str) -> list[str]:
    from framegate import spec_questions

    path = cfg.feature_out(feature) / spec_questions.FILE
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    return re.findall(r"(?m)^S\d+\. .*", text)


def evaluate(stdin_text: str) -> tuple[int, str]:
    data = parse_input(stdin_text)
    root = None if in_agent_run() else find_root_fast(data.get("cwd"))
    if root is None:
        return 0, ""
    try:
        cfg = load_config(root)
        if said.by_harness(data):
            return 0, ""
        said.record(cfg, data)
        specs = cfg.root / cfg.paths.specs
        dirs = [d for d in sorted(specs.iterdir()) if d.is_dir()] if specs.is_dir() else []
        seen = {d.name: {**spec_hashes(d), QUESTIONS: _questions(cfg, d.name)} for d in dirs}
        cfg.out_dir.mkdir(parents=True, exist_ok=True)
        marker(cfg).write_text(json.dumps(seen, indent=1), encoding="utf-8")
    except (ConfigError, OSError):
        pass
    return 0, ""


def changed_files(cfg: Config, feature: str) -> list[str]:
    path, spec_dir = marker(cfg), cfg.spec_dir(feature)
    if not os.environ.get(CHAT_ENV, "").strip() or not path.is_file() or not spec_dir.is_dir():
        return []
    try:
        seen = json.loads(path.read_text(encoding="utf-8")).get(feature) or {}
    except (OSError, ValueError, AttributeError):
        return []
    now = spec_hashes(spec_dir)
    names = {*seen, *now} - {QUESTIONS}
    return sorted(name for name in names if seen.get(name) != now.get(name))


def questions_shown(cfg: Config, feature: str, lines: list[str]) -> bool:
    path = marker(cfg)
    if not os.environ.get(CHAT_ENV, "").strip() or not path.is_file():
        return True
    try:
        seen = json.loads(path.read_text(encoding="utf-8")).get(feature) or {}
    except (OSError, ValueError, AttributeError):
        return True
    return set(lines) <= set(seen.get(QUESTIONS) or [])


def refuse_unseen(cfg: Config, feature: str) -> None:
    changed = changed_files(cfg, feature)
    if changed:
        from framegate.orchestrator import WorkflowError

        raise WorkflowError(
            f"The spec changed after the user's last message ({cfg.paths.specs}/{feature}/: "
            f"{', '.join(changed)}); an OK counts only for the spec the user saw. Show the "
            "changed brief sections, ask again, and approve after the user's next OK."
        )
