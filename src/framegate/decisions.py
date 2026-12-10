from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from framegate import knowledge
from framegate.config import Config
from framegate.report import Assumption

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
IMPLEMENTER, REVIEWER = "implementer", "reviewer"
#: who asks the final-gate question of a decision without a source (open_questions.md tag)
WHO = "decision"
VERDICT = re.compile(
    rf"^\s*[-*]\s*(D\d+)\s*:\s*(?:no source|source:\s*({'|'.join(SOURCES[:3])})\b[\s,:]*(.*?))\s*$",
    re.I,
)
LINE = re.compile(rf"^\s*[-*]\s*({'|'.join(KINDS)})\s*\[([^\]]*)\]\s*:?\s*(.+?)\s*$", re.I)
SOURCE = re.compile(rf"\s*\(source:\s*({'|'.join(SOURCES)})\b[\s,:;]*(.*)\)[\s.;,]*$", re.I)
NONE = re.compile(r"^\s*(?:[-*]\s*)?(?:decisions|assumptions)\s*:\s*none\b", re.I)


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
    judged: str = ""


def _row(r: knowledge.Record) -> Decision:
    d = r.data
    ids = knowledge.named([r], knowledge.REQ)
    return Decision(r.id, r.aspect, r.text, r.source, d["ref"], ids, r.by, d["where"], d["judged"])


def _record(d: Decision) -> knowledge.Record:
    subjects = [knowledge.subject(knowledge.REQ, i) for i in d.spec_ids]
    data = {"ref": d.ref, "where": d.where, "judged": d.judged}
    return knowledge.Record(
        knowledge.DECISION, subjects, d.kind, d.text, d.source, d.id, d.by, data
    )


def read(cfg: Config, feature: str) -> list[Decision]:
    rows = knowledge.of(knowledge.read(cfg, feature), (knowledge.DECISION,))
    return [_row(r) for r in rows]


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
    rows = read(cfg, feature)
    row = Decision(_next(rows), kind, text.strip(), source, ref, spec_ids or [], by, where)
    _write(cfg, feature, [*rows, row])
    return row


def _next(rows: list[Decision]) -> str:
    return f"D{max((int(r.id[1:]) for r in rows), default=0) + 1}"


def _write(cfg: Config, feature: str, rows: list[Decision]) -> None:
    knowledge.replace(cfg, feature, (knowledge.DECISION,), [_record(r) for r in rows])


def sections(note: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    where = ""
    for line in note.splitlines():
        if line.startswith("## "):
            where = line.lstrip("#").strip()
            out[where] = []
        elif line.strip():
            out.setdefault(where, []).append(line)
    return out


def parse(note: str) -> list[Decision]:
    out = []
    for where, lines in sections(note).items():
        for m in filter(None, map(LINE.match, lines)):
            text = m.group(3)
            src = SOURCE.search(text)
            ids = [x.strip() for x in m.group(2).split(",")]
            out.append(
                Decision(
                    "",
                    m.group(1).lower(),
                    text[: src.start()] if src else text,
                    src.group(1).lower() if src else "",
                    src.group(2).strip() if src else "",
                    [i for i in ids if i and i.lower() != "none"],
                    where=where,
                )
            )
    return out


def unlogged(note: str) -> list[str]:
    return [
        where
        for where, lines in sections(note).items()
        if not any(LINE.match(x) or NONE.match(x) for x in lines)
    ]


def take(cfg: Config, feature: str, note: str, by: str = IMPLEMENTER) -> None:
    heads = set(sections(note))
    old = read(cfg, feature)
    found = {(r.where, r.kind, r.text): r for r in parse(note)}
    rows = [
        r for r in old if r.by != by or r.where not in heads or (r.where, r.kind, r.text) in found
    ]
    have = {(r.where, r.kind, r.text) for r in rows if r.by == by}
    numbered = list(old)
    for key, row in found.items():
        if key not in have:
            numbered.append(replace(row, id=_next(numbered), by=by))
            rows.append(numbered[-1])
    if rows != old:
        _write(cfg, feature, rows)


def judge(cfg: Config, feature: str, review: str, by: str = REVIEWER) -> None:
    old = read(cfg, feature)
    said = {m.group(1).upper(): m for m in map(VERDICT.match, review.splitlines()) if m}
    rows = []
    for row in old:
        m = said.get(row.id)
        if m and row.source != "answer":
            source, ref = (m.group(2) or "").lower(), (m.group(3) or "").strip()
            row = replace(row, source=source, ref=ref, judged=by)
        rows.append(row)
    if rows != old:
        _write(cfg, feature, rows)
    take(cfg, feature, review, by)


def answer(cfg: Config, feature: str, row_id: str, text: str) -> Decision:
    rows = read(cfg, feature)
    hit = next((r for r in rows if r.id.lower() == row_id.lower()), None)
    if hit is None or not text.strip():
        raise ValueError(f"{row_id}: no such decision of {feature}, or no answer given")
    new = replace(hit, source="answer", ref=text.strip())
    _write(cfg, feature, [new if r is hit else r for r in rows])
    return new


def assumptions(cfg: Config, feature: str) -> list[Assumption]:
    return [
        Assumption(
            r.where,
            ", ".join(r.spec_ids) or "none",
            r.text if r.kind == "assumption" else f"{r.kind}: {r.text}",
        )
        for r in read(cfg, feature)
        if r.kind == "assumption" or not r.source
    ]


def retro_items(cfg: Config, feature: str) -> list[Assumption]:
    rows = sorted(read(cfg, feature), key=lambda r: (r.kind, r.spec_ids))
    return [
        Assumption(
            r.where,
            ", ".join(r.spec_ids) or "none",
            f"{r.kind} ({f'{r.source} {r.ref}'.strip() or 'no source'}): {r.text}",
        )
        for r in rows
    ]


def unsourced(rows: list[Decision]) -> list[Decision]:
    return [r for r in rows if not r.source]


def question(row: Decision) -> str:
    ids = ", ".join(row.spec_ids) or "no spec ID"
    by = f", logged by the {row.by}" if row.by else ""
    return (
        f"{row.id} ({row.kind}, {ids}{by}): {row.text.rstrip('. ')}. Nothing states this: no "
        "spec file, no code and no doc. A: keep it as built (default) / B: change it: write "
        "what it should be."
    )


def ask(cfg: Config, feature: str, open_now: list[str], skip: frozenset[str]) -> list[str]:
    found = [
        f"[{WHO}] {question(r)}"
        for r in unsourced(read(cfg, feature))
        if r.id not in skip and not any(q.startswith(f"[{WHO}] {r.id} ") for q in open_now)
    ]
    if found:
        with open(cfg.feature_out(feature) / "open_questions.md", "a", encoding="utf-8") as fh:
            fh.writelines(f"- {q}\n" for q in found)
    return found


def line(row: Decision) -> str:
    ids = ", ".join(row.spec_ids) or "none"
    source = f"{row.source} {row.ref}".strip() or "no source"
    return f"- {row.id} {row.kind} [{ids}]: {row.text} ({source})"


def run(cfg: Config, args: Any, echo: Callable[[str], None] = print) -> int:
    if args.answer:
        try:
            echo(line(answer(cfg, args.feature, args.answer[0], " ".join(args.answer[1:]))))
        except ValueError as e:
            echo(f"error: {e}")
            return 1
        return 0
    rows = read(cfg, args.feature)
    echo(f"{len(rows)} decision(s) of {args.feature}, {len(unsourced(rows))} without a source.")
    for row in rows:
        echo(line(row))
    return 0
