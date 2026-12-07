from __future__ import annotations

import pathlib
import re
from typing import Any

from framegate.report import short_name

WHO = "triage"
HIGH = re.compile(r"\*\*\s*(?:high|critical)\s*\*\*|\bseverity\s*:\s*(?:high|critical)\b", re.I)
ASK = (
    " A: later: a follow-up task covers the case (the deferred list) (default) / "
    "B: the spec stands: nothing to do / C: now: the spec gets the case and it is built."
)
MAX_TEXT = 300


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 3] + "..."


def questions(review: str, records: list[dict[str, Any]]) -> list[str]:
    out = []
    for r in records:
        name = short_name(str(r.get("test") or ""))
        if r.get("verdict") != "DISMISSED" or not name:
            continue
        line = next((x for x in review.splitlines() if re.search(rf"\b{re.escape(name)}\b", x)), "")
        if not HIGH.search(line):
            continue
        found = _clip(line.lstrip("-* "))
        out.append(
            "The reviewer rated this finding high and the triage dismissed it against the "
            f"spec: {found} Triage: {_clip(str(r.get('reason') or 'no reason given'))}{ASK}"
        )
    return out


def ask(folder: pathlib.Path, records: list[dict[str, Any]]) -> int:
    path = folder / "review.md"
    found = questions(path.read_text(encoding="utf-8") if path.is_file() else "", records)
    if found:
        with open(folder / "open_questions.md", "a", encoding="utf-8") as fh:
            fh.writelines(f"- [{WHO}] {q}\n" for q in found)
    return len(found)
