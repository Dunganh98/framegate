from __future__ import annotations

import json
import pathlib
import re
from typing import Any

USED = "facts_used.json"
CORRECTED = "facts_corrected.json"


def _ids(path: pathlib.Path) -> list[str] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return [str(x) for x in data] if isinstance(data, list) else None


def facts(driver: pathlib.Path) -> dict[str, Any]:
    try:
        text = (driver / "facts.md").read_text(encoding="utf-8")
    except OSError:
        return {"facts": None, "facts_used": None, "corrections": None}
    known = set(re.findall(r"(?m)^- (F\d+) \[", text))
    used = _ids(driver / USED)
    if used is None:
        try:
            log = (driver / "log.md").read_text(encoding="utf-8", errors="replace")
            used = re.findall(r"fact (F\d+) given for", log)
        except OSError:
            pass
    corrected = _ids(driver / CORRECTED)
    if corrected is None:
        return {
            "facts": len(known),
            "facts_used": used and _sorted(used, known),
            "corrections": None,
        }
    objected = _sorted(corrected, known)
    return {
        "facts": len(known),
        "facts_used": _sorted([*(used or []), *objected], known),
        "corrections": len(objected),
    }


def _sorted(ids: list[str], known: set[str]) -> list[str]:
    return sorted(set(ids) & known)


def asked(row: dict[str, Any]) -> str:
    used, known = row.get("facts_used"), row.get("facts")
    if known is None:
        return "-"
    return f"{'-' if used is None else len(used) - (row.get('corrections') or 0)}/{known}"
