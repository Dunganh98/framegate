from __future__ import annotations

import difflib
import io
import json
import pathlib
from collections.abc import Callable, Mapping, Sequence
from typing import Any

Op = tuple[str, int, int, int, int]
Ops = Sequence[Op]


def _ops(before: str, after: str) -> tuple[list[str], list[str], Ops]:
    a, b = before.splitlines(keepends=True), after.splitlines(keepends=True)
    return a, b, list(difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes())


def lines_beyond(before: str, after: str, lines: set[int]) -> int:
    count = 0
    for tag, i1, i2, _, _ in _ops(before, after)[2]:
        if tag == "equal":
            continue
        if i2 > i1:
            count += sum(1 for k in range(i1 + 1, i2 + 1) if k not in lines)
        elif i1 not in lines and i1 + 1 not in lines:
            count += 1
    return count


def merge_scoped(before: str, after: str, lines: set[int]) -> str:
    a, b, ops = _ops(before, after)
    out: list[str] = []
    for tag, i1, i2, j1, j2 in ops:
        if tag == "replace" and i2 - i1 == j2 - j1:
            out += [b[j1 + k] if i1 + k + 1 in lines else a[i1 + k] for k in range(i2 - i1)]
            continue
        touched = range(i1 + 1, i2 + 1) if i2 > i1 else range(i1, i1 + 2)
        out += b[j1:j2] if tag != "equal" and any(k in lines for k in touched) else a[i1:i2]
    return "".join(out)


def carried(before: str, after: str, lines: set[int]) -> set[int]:
    out: set[int] = set()
    for tag, i1, i2, j1, j2 in _ops(before, after)[2]:
        if tag == "equal":
            out |= {j1 + k + 1 for k in range(i2 - i1) if i1 + k + 1 in lines}
        else:
            out |= set(range(j1 + 1, j2 + 1))
    return out


def after_lint(
    root: pathlib.Path, before: dict[str, bytes], lines: dict[str, set[int] | None]
) -> dict[str, int]:
    left: dict[str, int] = {}
    for f, old in before.items():
        new = (root / f).read_bytes()
        mine = lines.get(f)
        if new == old:
            continue
        if mine is not None:
            try:
                was, now = old.decode("utf-8"), new.decode("utf-8")
            except UnicodeDecodeError:
                was = now = ""
            beyond = lines_beyond(was, now, mine)
            if beyond:
                (root / f).write_bytes(old)
                left[f] = beyond
                continue
            lines[f] = carried(was, now, mine)
        before[f] = new
    return left


def safe_fixes(text: str, found: Sequence[Mapping[str, Any]], lines: set[int]) -> str:
    """`text` with the safe fixes of the findings (ruff's JSON report) that start on `lines`."""
    starts = [0]
    for row in io.StringIO(text, newline="").readlines():
        starts.append(starts[-1] + len(row))

    def at(place: Mapping[str, int]) -> int:
        return starts[min(place["row"], len(starts)) - 1] + place["column"] - 1

    taken: set[tuple[int, int, str]] = set()
    for d in found:
        fix = d.get("fix") or {}
        if fix.get("applicability") != "safe" or d["location"]["row"] not in lines:
            continue
        new = {(at(e["location"]), at(e["end_location"]), e["content"]) for e in fix["edits"]}
        new -= taken
        if not any(a == x or (a < y and x < b) for a, b, _ in new for x, y, _ in taken):
            taken |= new
    for a, b, content in sorted(taken, reverse=True):
        text = text[:a] + content + text[b:]
    return text


def on_lines(path: pathlib.Path, lines: set[int], report: Callable[[], str]) -> set[int]:
    """Apply safe_fixes to the file until none is left (a fix can make room for the next);
    returns where `lines` are afterwards."""
    for _ in range(4):
        try:
            was = path.read_bytes().decode("utf-8")
            found = json.JSONDecoder().raw_decode(report())[0]
            now = safe_fixes(was, found, lines)
        except (ValueError, LookupError, TypeError, AttributeError):
            break
        if now == was:
            break
        path.write_bytes(now.encode("utf-8"))
        lines = carried(was, now, lines)
    return lines
