from __future__ import annotations

from framegate import decisions, graph
from framegate.config import Config

MAX_LINES = 15
ASK = (
    "Ask the human about each decision without a source; their answer is recorded with "
    "`framegate decide {feature} D<n> <answer>`."
)
NAMES = "New names that no spec file and no decision names (ask what they are for):"
LOOSE = "Changed code that no test of the task names (a hint; the coverage check is the proof):"


def unexplained_names(cfg: Config, feature: str, g: graph.Graph) -> list[str]:
    folder = cfg.spec_dir(feature)
    files = sorted(folder.glob("*.md")) if folder.is_dir() else []
    said = [p.read_text(encoding="utf-8") for p in files]
    said += [f"{r.text} {r.ref}" for r in decisions.read(cfg, feature)]
    text = "\n".join(said)
    out = []
    for node in graph.new_names(g):
        name = node.rsplit("::", 1)[-1]
        if not name.startswith("_") and not graph.word(name).search(text):
            out.append(node)
    return out


def _block(title: str, found: list[str]) -> list[str]:
    if not found:
        return []
    more = [f"- ... {len(found) - MAX_LINES} more"] if len(found) > MAX_LINES else []
    return ["", title, *(f"- {x}" for x in found[:MAX_LINES]), *more]


def lines(cfg: Config, feature: str) -> list[str]:
    rows = decisions.read(cfg, feature)
    g = graph.read(cfg, feature)
    names, loose = unexplained_names(cfg, feature, g), graph.unreached(g)
    if not (rows or names or loose):
        return []
    ask = decisions.unsourced(rows)
    out = ["", f"## Decisions: {len(rows)} logged, {len(ask)} without a source", ""]
    out += [decisions.line(r) for r in rows] or ["None logged."]
    out += ["", ASK.format(feature=feature)] if ask else []
    return [*out, *_block(NAMES, names), *_block(LOOSE, loose)]
