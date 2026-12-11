"""The final gate's questions as the human sees them.

The final gate has numbered items (parked work, the provisional steps, the open questions;
`Orchestrator.final_items`). framegate asks them (gate_items.py): an item that asks the same
as an earlier one, or about a test an earlier one is about, is not asked again. The human
sees the questions numbered 1..k; `BriefPlan` maps those numbers back to the gate items, and
`expand_answers` turns the human's answers into answers for every gate item (the same
question: the other one's answer). The summary agent's final_brief.md holds the rest of the
brief; its `## Decisions I made` lines are shown as they are."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from framegate import defaults

#: first line of an answers.md mapped to the gate items (`expand_answers`)
MAPPED_HEADER = "# Answers (final gate, numbered by gate item)"
_ENTRY = re.compile(r"^(?:[-*+]|\d+[.)])\s+(.*)$")
_TAG = re.compile(r"^\[(\d+)\]\s*(.*)$", re.S)
_SAME_AS = re.compile(r"\bsame as (?:item |question )?\[?(\d+)\]?", re.I)


@dataclass
class Entry:
    tag: int | None  # the gate-item number, None when the entry names none
    text: str  # without the tag; continuation lines joined with newlines
    num: int | None = None  # the list number of a `N. text` line


@dataclass
class BriefPlan:
    #: (gate item, text) the human is asked, in the order shown (1..k)
    questions: list[tuple[int, str]] = field(default_factory=list)
    #: (None, the decision) the summary agent wrote, shown as "Decisions I made"
    decided: list[tuple[int | None, str]] = field(default_factory=list)
    #: (gate item, reason, the item it repeats or None), not shown
    left_out: list[tuple[int, str, int | None]] = field(default_factory=list)

    @property
    def remapped(self) -> bool:
        """The brief's numbers differ from the gate items' (an answer must be mapped)."""
        hidden = any(t is not None for t, _ in self.decided) or bool(self.left_out)
        return hidden or [t for t, _ in self.questions] != list(range(1, len(self.questions) + 1))


def entries(lines: list[str]) -> list[Entry]:
    """Top-level `- x` / `N. x` lines of a brief section (indented lines continue the entry
    above) -> entries, with the leading `[N]` gate-item tag split off."""
    out: list[Entry] = []
    for line in lines:
        m = _ENTRY.match(line)
        if m and not line[:1].isspace():
            text = m.group(1).strip()
            t = _TAG.match(text)
            n = re.match(r"^(\d+)[.)]", line)
            out.append(
                Entry(
                    int(t.group(1)) if t else None,
                    t.group(2).strip() if t else text,
                    int(n.group(1)) if n else None,
                )
            )
        elif out and line.strip():
            out[-1].text = (out[-1].text + "\n" + line.strip()).strip()
    return out


def sections(text: str) -> dict[str, list[str]]:
    """A brief file (final_brief.md, the `## What the tests check` part of test_review.md) ->
    {heading in lower case: its non-empty lines}."""
    out: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = out.setdefault(line[3:].strip().lower(), [])
        elif current is not None and line.strip() and not line.startswith("#"):
            current.append(line.rstrip())
    return out


def merge_problem(items: list[str], tag: int, same: int) -> str:
    """Why gate item `tag` cannot take the answer of item `same` ("" = it can)."""
    a, b = items[tag - 1], items[same - 1]
    if defaults.no_default(a) != defaults.no_default(b):
        return "one has no default, the other has one"
    shape = [(defaults.options(q), defaults.default_option(q)[0]) for q in (a, b)]
    return "" if shape[0] == shape[1] else "their options or defaults differ"


def expand_answers(p: BriefPlan, given: list[dict[str, Any]], items: list[str]) -> str:
    """answers.md numbered as the brief showed the questions -> answers.md numbered by gate
    item, with an answer for every item the brief decided or left out."""
    out: dict[int, tuple[str, str]] = {}
    for it in given:
        k = int(it["n"])
        if 1 <= k <= len(p.questions):
            tag, text = p.questions[k - 1]
            out[tag] = (str(it.get("q") or text), str(it.get("a") or ""))
    for dtag, decision in p.decided:
        if dtag is not None and dtag not in out:
            out[dtag] = (items[dtag - 1], f"Default: {decision} (decided in the final brief)")
    for tag, reason, same in p.left_out:
        if tag in out:
            continue
        if same is not None and same in out:
            out[tag] = (items[tag - 1], f"Same as item {same}: {out[same][1]}")
        else:
            out[tag] = (items[tag - 1], f"No answer needed (left out of the brief: {reason})")
    lines = [MAPPED_HEADER, ""]
    for tag in sorted(out):
        q, a = out[tag]
        q_lines = q.strip().splitlines() or [""]
        a_lines = a.strip().splitlines() or [""]
        lines.append(f"{tag}. Q: {q_lines[0]}")
        lines += [f"      {x}" for x in q_lines[1:]]
        lines.append(f"   A: {a_lines[0]}")
        lines += [f"      {x}" for x in a_lines[1:]]
    return "\n".join(lines) + "\n"
