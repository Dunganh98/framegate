"""Which files a check's output names, and a failing lint / format / typecheck / imports
check judged by the lines the task itself wrote.

Seen live (three replay runs on three repositories): a format check that wanted to reformat a
file from before the feature, 353 lint findings in a repository that never configured the
linter. Every step gate blamed the feature, the steps parked, and the run reached the final
gate with nothing built. So a finding counts only in a file the task changed, and there only
on a line the task wrote (not on old lines, not on lines only the formatter rewrote).
"""

from __future__ import annotations

import pathlib
import re
from collections import Counter
from collections.abc import Callable

from framegate.adapters.base import CheckResult, LanguageAdapter
from framegate.config import Config
from framegate.state import log_event, read_events

#: under a lint / format / typecheck / imports check: the findings that are not the task's
LEFT_OUT = "not on the task's own lines (left out)"
OLD = "old formatting outside the task's lines (left as it is)"


def log_debt(adapter: LanguageAdapter, feature: str) -> None:
    beyond = getattr(adapter, "format_beyond", None) or {}
    left = dict(getattr(adapter, "format_left", None) or {})
    odd = list(getattr(adapter, "format_unproven", None) or ())
    if beyond or left or odd:
        log_event(adapter.cfg, feature, "format_debt", files=beyond, left=left, unproven=odd)


def formatted_note(cfg: Config, feature: str) -> str:
    lines: dict[str, int] = {}
    apart: set[str] = set()
    odd: set[str] = set()
    for e in read_events(cfg, feature):
        if e.get("kind") == "format_debt":
            for f, n in (e.get("files") or {}).items():
                lines[f] = max(lines.get(f, 0), int(n or 0))
            odd.update(e.get("unproven") or [])
        elif e.get("kind") == "format_commit":
            apart.update(e.get("files") or [])
    if not lines and not apart and not odd:
        return ""
    listed = ", ".join(
        f"{f} ({lines[f]} lines)" if f in lines else f for f in sorted({*lines, *apart})
    )
    note = (
        "\n\nThe formatter rewrote old lines of these files (same code, by design: never a "
        f"finding, never ask to revert them; committed apart as `{feature}: format ...` where "
        "they do not touch the task's lines; read them only when the task's own changes do "
        f"not explain a failure): {listed or 'none'}."
    )
    if odd:
        note += (
            " Not proven the same code after formatting (read the formatter's changes there "
            f"as code changes): {', '.join(sorted(odd))}."
        )
    return note


def _path_regex(adapter: LanguageAdapter) -> re.Pattern[str]:
    sfx = "|".join(re.escape(s.lstrip(".")) for s in adapter.source_suffixes) or r"\w+"
    # the line number a tool puts behind the file: `x.py:12:`, `x.py(12,5)`, `x.py", line 12`
    return re.compile(
        rf'(?P<path>(?:[A-Za-z]:)?[\w.\-/\\]+\.(?:{sfx}))\b(?:(?::|\(|", line )(?P<line>\d+))?'
    )


def line_refs(adapter: LanguageAdapter, line: str) -> dict[str, int | None]:
    """Repository file (posix, relative to the root) -> the line number one output line
    names behind it (None = none)."""
    root = adapter.cfg.root.resolve()
    found: dict[str, int | None] = {}
    for m in _path_regex(adapter).finditer(line):
        path = pathlib.Path(m.group("path").replace("\\", "/"))
        try:
            rel = (path if path.is_absolute() else root / path).resolve().relative_to(root)
        except (ValueError, OSError):
            continue
        if (root / rel).is_file():
            found[rel.as_posix()] = int(m.group("line")) if m.group("line") else None
    return found


def line_files(adapter: LanguageAdapter, line: str) -> set[str]:
    """Repository files one output line names."""
    return set(line_refs(adapter, line))


def file_counts(adapter: LanguageAdapter, text: str) -> dict[str, int]:
    """File -> the number of output lines that name it. A tool prints the same number of
    such lines per finding from run to run, so a higher number means more findings."""
    counts: Counter[str] = Counter()
    for line in text.splitlines():
        counts.update(line_files(adapter, line))
    return dict(counts)


def without_files(
    adapter: LanguageAdapter, res: CheckResult, files: set[str], why: str
) -> CheckResult:
    """A failing check without the output lines that name only `files`; PASS when no other
    line names a file."""
    if res.status != "FAIL" or res.tool_failure or not files:
        return res
    kept: list[str] = []
    named = dropped = 0
    for line in res.output.splitlines():
        refs = line_files(adapter, line)
        if refs and refs <= files:
            dropped += 1
            continue
        named += bool(refs)
        kept.append(line)
    if not dropped:
        return res
    note = f"{why}: {dropped} file(s)"
    return CheckResult("FAIL", "\n".join(kept), note) if named else CheckResult("PASS", "", note)


def left_as_is(adapter: LanguageAdapter, res: CheckResult, kept: str) -> CheckResult:
    res = without_files(adapter, res, set(adapter.format_kept), kept)
    return without_files(adapter, res, set(adapter.format_left), OLD)


def in_changed(
    adapter: LanguageAdapter,
    changed: set[str],
    res: CheckResult,
    task_lines: Callable[[str], set[int] | None] | None = None,
) -> CheckResult:
    """A failing check with only the task's findings: PASS when it has none. A finding is
    the task's when it names a `changed` file and, where it names a line and `task_lines`
    (file -> the lines the task wrote, None = all) is given, one of those lines. The output
    is read in blocks (separated by an empty line: ruff prints one per finding); a block
    without a finding of the task is dropped, and so is such a line (mypy: one line per
    finding). An output that names no file stays as it is: it cannot be told whose it is."""
    if res.status != "FAIL" or res.tool_failure:
        return res

    def ours(refs: dict[str, int | None]) -> bool:
        for file, n in refs.items():
            if file not in changed:
                continue
            wrote = task_lines(file) if task_lines and n is not None else None
            if wrote is None or n in wrote:
                return True
        return False

    kept: list[str] = []
    mine = other = 0
    for block in re.split(r"\n[ \t]*\n", res.output):
        lines = [(line, line_refs(adapter, line)) for line in block.splitlines()]
        keep = [line for line, refs in lines if not refs or ours(refs)]
        hits = sum(1 for _, refs in lines if ours(refs))
        mine += hits
        other += len(lines) - len(keep)
        if hits or not any(refs for _, refs in lines):
            kept.append("\n".join(keep))
    if not other:
        return res
    left_out = f"{LEFT_OUT}: {other} line(s)"
    if not mine:
        return CheckResult("PASS", res.output, left_out)
    return CheckResult("FAIL", "\n\n".join(kept) + f"\n\n({left_out})", left_out)
