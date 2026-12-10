from __future__ import annotations

import json
from collections.abc import Collection, Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from framegate.config import Config

FILE = "knowledge.jsonl"
SPEC, REPO, DECISION = "spec statement", "repo fact", "decision"
REQ, STEP, TEST, CODE, FILE_OF, DEP = "req", "step", "test", "code", "file", "dep"
IS = "is"


@dataclass(frozen=True)
class Record:
    kind: str
    subjects: list[str]
    aspect: str = ""
    text: str = ""
    source: str = ""
    id: str = ""
    by: str = ""
    data: dict[str, str] = field(default_factory=dict)


def subject(prefix: str, name: str) -> str:
    return f"{prefix}:{name}"


def split(subj: str) -> tuple[str, str]:
    prefix, _, name = subj.partition(":")
    return prefix, name


def named(rows: Iterable[Record], prefix: str) -> list[str]:
    found = (split(s) for r in rows for s in r.subjects)
    return [name for p, name in found if p == prefix]


def read(cfg: Config, feature: str) -> list[Record]:
    path = cfg.feature_out(feature) / FILE
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        return [Record(**json.loads(line)) for line in lines if line.strip()]
    except (OSError, ValueError, TypeError):
        return []


def of(rows: Iterable[Record], kinds: Collection[str]) -> list[Record]:
    return [r for r in rows if r.kind in kinds]


def replace(cfg: Config, feature: str, kinds: Collection[str], rows: list[Record]) -> None:
    kept = [r for r in read(cfg, feature) if r.kind not in kinds]
    path = cfg.feature_out(feature) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(asdict(r)) + "\n" for r in [*kept, *rows])
    path.write_text(text, encoding="utf-8", newline="\n")


def about(rows: Iterable[Record], query: str) -> list[Record]:
    q = query.lower()
    return [r for r in rows if any(q in s.lower() for s in r.subjects)]


def line(r: Record) -> str:
    head = " ".join(x for x in (r.id, r.kind) if x)
    what = f" {r.aspect}" if r.aspect and r.aspect != IS else ""
    extra: list[Any] = [r.source or ("no source" if r.kind == DECISION else ""), r.data.get("ref")]
    tail = " ".join(x for x in extra if x)
    text = f": {r.text}" if r.text else ""
    return f"- {head} [{', '.join(r.subjects)}]{what}{text}" + (f" ({tail})" if tail else "")
