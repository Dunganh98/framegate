from __future__ import annotations

import re

from framegate import doc_proposals
from framegate.config import Config

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
DOC_LINE_HOW = (
    f"proposes no text. Write `{doc_proposals.IMPORTANT_FORMAT}` (`-> code now: <what the code "
    "does>` where the task's code contradicts the doc); a doc the task leaves as it is gets no "
    'line ("None." when no doc changes)'
)


def unfenced(text: str) -> list[str]:
    out: list[str] = []
    fence = ""
    for line in _COMMENT.sub("", text).splitlines():
        m = _FENCE.match(line)
        if fence:
            if m and m.group(1).startswith(fence) and not line.strip().strip("`~"):
                fence = ""
            out.append("")
        elif m:
            fence = m.group(1)
            out.append("")
        else:
            out.append(line)
    return out


def doc_line_problems(cfg: Config, feature: str) -> list[str]:
    path = cfg.spec_dir(feature) / "requirements.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    lines = doc_proposals._bullets(doc_proposals._spec_section(text))
    found = [doc_proposals.spec_proposal(x) for x in lines]
    return [
        f'requirements.md, {doc_proposals.SECTION}: "{" ".join(p.text.split())[:80]}" '
        f"{DOC_LINE_HOW}"
        for p in found
        if p.important and not doc_proposals._LINE.match(p.text)
    ]
