from __future__ import annotations

import re

_FILE = re.compile(r"[\w./\\-]*\w\.(?:md|rst)\b", re.I)
_END = re.compile(r":\s*(?:today|the doc says|your text)\s*:|:\s", re.I)
_ANCHOR = re.compile(r"§\s*([\w.]*\w)")
_NUMBER = re.compile(r"\b(?:about\s+)?lines?\s+\d+(?:\s*[-–]\s*\d+)?", re.I)
_FILLER = frozenset("the a an of in and its to about section heading line lines".split())
SHARE = 0.5


def place(text: str) -> tuple[str, set[str], set[str]]:
    m = _FILE.search(text)
    if not m:
        return "", set(), set()
    end = _END.search(text, m.end())
    where = _NUMBER.sub(" ", text[m.end() : end.start() if end else len(text)])
    words = set(re.findall(r"[a-z0-9_]+", where.lower())) - _FILLER
    return m.group(0).replace("\\", "/").lower(), set(_ANCHOR.findall(where)), words


def same(one: str, other: str) -> bool:
    file, anchors, words = place(one)
    file2, anchors2, words2 = place(other)
    if not file or file != file2:
        return False
    if anchors & anchors2:
        return True
    least = min(len(words), len(words2))
    return least > 0 and len(words & words2) >= SHARE * least and not (anchors and anchors2)
