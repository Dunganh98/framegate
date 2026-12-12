from __future__ import annotations

import hashlib
import json
import os
import pathlib

from framegate.config import Config, ConfigError, load_config
from framegate.hooks import find_root_fast, in_agent_run, parse_input

CHAT_ENV = "CLAUDECODE"


def marker(cfg: Config) -> pathlib.Path:
    return cfg.out_dir / "seen_specs.json"


def spec_hashes(spec_dir: pathlib.Path) -> dict[str, str]:
    return {
        p.relative_to(spec_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(spec_dir.rglob("*"))
        if p.is_file()
    }


def evaluate(stdin_text: str) -> tuple[int, str]:
    root = None if in_agent_run() else find_root_fast(parse_input(stdin_text).get("cwd"))
    if root is None:
        return 0, ""
    try:
        cfg = load_config(root)
        specs = cfg.root / cfg.paths.specs
        dirs = [d for d in sorted(specs.iterdir()) if d.is_dir()] if specs.is_dir() else []
        seen = {d.name: spec_hashes(d) for d in dirs}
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
    return sorted(name for name in {*seen, *now} if seen.get(name) != now.get(name))


def refuse_unseen(cfg: Config, feature: str) -> None:
    changed = changed_files(cfg, feature)
    if changed:
        from framegate.orchestrator import WorkflowError

        raise WorkflowError(
            f"The spec changed after the user's last message ({cfg.paths.specs}/{feature}/: "
            f"{', '.join(changed)}); an OK counts only for the spec the user saw. Show the "
            "changed brief sections, ask again, and approve after the user's next OK."
        )
