from __future__ import annotations

import re

from framegate import references
from framegate.adapters.base import CheckResult, LanguageAdapter, changed_lines
from framegate.checks.frame_diff import changed_src_files
from framegate.config import Config
from framegate.state import GitError, git

NAME = "no new docstrings or spec IDs in source"
ADVICE = (
    "Lines this run added to source files. Write no new docstring and no spec ID in source "
    "code: delete these. A docstring from before the run may be reworded where your change "
    "makes it wrong."
)


def _squeeze(text: str) -> str:
    return " ".join(text.split())


def _is_test(cfg: Config, rel: str) -> bool:
    folders = (cfg.paths.tests, cfg.paths.review_tests)
    return any(rel.startswith(t.rstrip("/") + "/") for t in folders if t)


def _at(cfg: Config, base: str, rel: str) -> str:
    try:
        return git(cfg, "show", f"{base}:{rel}")
    except GitError:
        return ""


def problems(adapter: LanguageAdapter, feature: str = "", base: str = "HEAD") -> list[str]:
    cfg = adapter.cfg
    suffixes = tuple(adapter.source_suffixes)
    ported = references.port_targets(cfg, feature)  # they carry the reference's text
    files = [
        f
        for f in changed_src_files(adapter, base)
        if (not suffixes or f.endswith(suffixes)) and not _is_test(cfg, f) and f not in ported
    ]
    try:
        gone = git(cfg, "diff", "--name-only", "--diff-filter=D", base, "--", *cfg.src_roots)
    except GitError:
        gone = ""
    before = {f: _at(cfg, base, f) for f in [*files, *gone.split()]}
    old = {f: adapter.doc_blocks(text) or [] for f, text in before.items() if text}
    known = {_squeeze(d.text) for docs in old.values() for d in docs}
    spec_id = re.compile(cfg.id_pattern)
    out: list[str] = []
    for rel in files:
        text = (cfg.root / rel).read_text(encoding="utf-8", errors="replace")
        added = changed_lines(cfg, base, rel)
        for n, line in enumerate(text.splitlines(), 1):
            m = spec_id.search(line) if added is None or n in added else None
            if m:
                out.append(f"{rel}:{n}: spec ID {m.group(0)}")
        had = {d.owner for d in old.get(rel, [])}
        for d in adapter.doc_blocks(text) or []:
            touched = added is None or any(n in added for n in range(d.first, d.last + 1))
            if touched and d.owner not in had and _squeeze(d.text) not in known:
                out.append(f"{rel}:{d.first}: new docstring ({d.owner or 'the file'})")
    return sorted(out)


def check(adapter: LanguageAdapter, feature: str) -> CheckResult:
    found = problems(adapter, feature)
    if not found:
        return CheckResult("PASS", "")
    return CheckResult("FAIL", "\n".join([ADVICE, *(f"  {x}" for x in found)]), str(len(found)))


def followup_lines(adapter: LanguageAdapter, base: str | None) -> list[str]:
    cfg = adapter.cfg
    if not base or not cfg.docstring_check:
        return []
    suffixes = tuple(adapter.source_suffixes)
    counts = {}
    for rel in changed_src_files(adapter, base):
        path = cfg.root / rel
        if (suffixes and not rel.endswith(suffixes)) or _is_test(cfg, rel) or not path.is_file():
            continue
        n = len(adapter.doc_blocks(path.read_text(encoding="utf-8", errors="replace")) or [])
        if n:
            counts[rel] = n
    if not counts:
        return []
    return [
        f"## Docstrings in the files the task changed: {len(counts)} file(s)",
        "",
        *(f"- {rel}: {n} docstring(s)" for rel, n in sorted(counts.items())),
        "",
        "Follow-up to offer (default: skip): ONE refactor task that removes the docstrings of "
        "these files (/framegate:refactor <name>). No gate item; one line in the summary.",
    ]
