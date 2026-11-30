from __future__ import annotations

from collections.abc import Callable

from framegate import risk
from framegate.config import CONFIG_FILE, Config, tomllib
from framegate.state import log_event

OFFER = (
    ". Your past final-gate decisions agree with this rating: `framegate auto on` (after "
    "this task) lets later low-risk gates pass without you; `framegate auto off` keeps "
    "every final gate yours and ends this note"
)
MODES = {"on": "auto", "off": "human"}


def decided(cfg: Config) -> bool:
    try:
        data = tomllib.loads((cfg.root / CONFIG_FILE).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return True
    return "final" in data.get("gates", {})


def offer(cfg: Config, rating: risk.Assessment) -> str:
    return OFFER if rating.auto and cfg.final_gate == "human" and not decided(cfg) else ""


def record_line(cfg: Config) -> str:
    blockers = risk.track_blockers(cfg, "")
    record = "met" if not blockers else "not met: " + "; ".join(blockers)
    if cfg.final_gate == "auto":
        state = "on"
    else:
        state = "off" + ("" if decided(cfg) or blockers else " (switch on: framegate auto on)")
    return f"Low-risk final gates without you: {state}. Track record {record}."


def run(cfg: Config, mode: str | None, echo: Callable[[str], None] = print) -> int:
    from framegate import preflight
    from framegate.setup_cmd import set_key

    if not mode:
        echo(record_line(cfg))
        return 0
    path = cfg.root / CONFIG_FILE
    tasks = [t.feature for t in preflight.local_tasks(cfg)]
    if mode == "on" and tasks:
        echo(
            f"error: {', '.join(tasks)} is in progress and keeps the gates it started with. "
            "Finish it, then run `framegate auto on`."
        )
        return 1
    try:
        text = set_key(path.read_text(encoding="utf-8"), "gates", "final", f'"{MODES[mode]}"')
        path.write_text(text, encoding="utf-8")
    except OSError as e:
        echo(f"error: {CONFIG_FILE} could not be changed: {e}")
        return 1
    log_event(cfg, "", "auto_final", mode=MODES[mode])
    cfg.final_gate = MODES[mode]
    echo(f'{CONFIG_FILE}: [gates] final = "{MODES[mode]}". Commit it: framegate commit-setup')
    echo(record_line(cfg))
    return 0
