from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from framegate.config import Config

FILE = "decisions.jsonl"
KINDS = (
    "assumption",
    "deviation",
    "workaround",
    "name",
    "signature",
    "default",
    "format",
    "error",
)
SOURCES = ("task", "code", "docs", "answer")


@dataclass(frozen=True)
class Decision:
    id: str
    kind: str
    text: str
    source: str = ""
    ref: str = ""
    spec_ids: list[str] = field(default_factory=list)
    by: str = ""
    where: str = ""


def read(cfg: Config, feature: str) -> list[Decision]:
    path = cfg.feature_out(feature) / FILE
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Decision(**json.loads(line)) for line in lines if line.strip()]


def add(
    cfg: Config,
    feature: str,
    kind: str,
    text: str,
    source: str = "",
    ref: str = "",
    spec_ids: list[str] | None = None,
    by: str = "",
    where: str = "",
) -> Decision:
    if kind not in KINDS:
        raise ValueError(f"kind {kind!r}: one of {', '.join(KINDS)}")
    if source and source not in SOURCES:
        raise ValueError(f"source {source!r}: one of {', '.join(SOURCES)}")
    if not text.strip():
        raise ValueError("a decision needs its text")
    number = len(read(cfg, feature)) + 1
    row = Decision(f"D{number}", kind, text.strip(), source, ref, spec_ids or [], by, where)
    path = cfg.feature_out(feature) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(asdict(row)) + "\n")
    return row


def unsourced(rows: list[Decision]) -> list[Decision]:
    return [r for r in rows if not r.source]
