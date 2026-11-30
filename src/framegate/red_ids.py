from __future__ import annotations

import collections
import xml.etree.ElementTree as ET
from typing import Any

from framegate.adapters.base import LanguageAdapter, parse_junit
from framegate.report import short_name
from framegate.specs import feature_ids
from framegate.state import read_contested, read_later_tests

NO_ID = "(no spec ID)"
MAX_TESTS = 10
RED = ("failed", "error")


def red_tests(adapter: LanguageAdapter, feature: str, since: float) -> list[str]:
    from framegate import gates

    cfg = adapter.cfg
    names: set[str] = set()
    for path in sorted(cfg.out_dir.glob("*.xml")):
        try:
            if path.stat().st_mtime < since - 1:
                continue
            names |= {c.name for c in parse_junit(path) if c.outcome in RED}
        except (OSError, ET.ParseError):
            continue
    known = gates.regression_baseline(cfg, feature)
    contested = {short_name(n) for n in read_contested(cfg)}
    later = read_later_tests(cfg)
    return sorted(
        n
        for n in names
        if n not in known and short_name(n) not in contested and not gates.is_test_at(n, later)
    )


def by_id(adapter: LanguageAdapter, feature: str, names: list[str]) -> dict[str, list[str]]:
    from framegate import gates

    try:
        tags = adapter.collect_req_tags() if names else {}
    except Exception:
        tags = {}
    own = feature_ids(adapter.cfg, feature)
    out: dict[str, list[str]] = {}
    for name in names:
        ids = sorted(i for i, places in tags.items() if i in own and gates.is_test_at(name, places))
        for key in ids or [NO_ID]:
            out.setdefault(key, []).append(name)
    return {key: tests[:MAX_TESTS] for key, tests in sorted(out.items())}


def event(adapter: LanguageAdapter, feature: str, since: float) -> dict[str, Any]:
    found = by_id(adapter, feature, red_tests(adapter, feature, since))
    return {"red_ids": found} if found else {}


def words(e: dict[str, Any]) -> str:
    found = e.get("red_ids") or {}
    parts = [f"{key}: {', '.join(short_name(t) for t in tests)}" for key, tests in found.items()]
    return "; red tests per spec ID: " + "; ".join(parts) if parts else ""


def lines(events: list[dict[str, Any]]) -> list[str]:
    gates_red: collections.Counter[str] = collections.Counter()
    for e in events:
        if e.get("kind") in ("gate", "final_gates") and not e.get("passed"):
            gates_red.update((e.get("red_ids") or {}).keys())
    if not gates_red:
        return []
    return [
        "Failed gates with red tests, per spec ID: "
        + ", ".join(f"{key} {n}" for key, n in gates_red.most_common())
    ]
