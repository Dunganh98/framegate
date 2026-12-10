from __future__ import annotations

import ast
import pathlib
import re
from typing import Any

from framegate.adapters import python_probe

DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _signature(node: ast.AST) -> str:
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        return f"class {node.name}({bases})" if bases else f"class {node.name}"
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
        return f"def {node.name}({ast.unparse(node.args)}){returns}"
    return ""


def _refs(node: ast.AST, own: str) -> list[str]:
    members = [m for m in getattr(node, "body", []) if isinstance(m, DEFS)]
    parts = [node] if not isinstance(node, ast.ClassDef) else ast.iter_child_nodes(node)
    found: set[str] = set()
    for part in parts:
        for n in ast.walk(part) if part not in members else []:
            if isinstance(n, ast.Name):
                found.add(n.id)
            elif isinstance(n, ast.Attribute):
                found.add(n.attr)
    return sorted(found - {own})


def _symbol(node: ast.AST, name: str, short: str) -> dict[str, Any]:
    return {
        "name": name,
        "line": getattr(node, "lineno", 0),
        "signature": _signature(node),
        "refs": _refs(node, short),
    }


def _assigned(node: ast.stmt) -> list[str]:
    targets = node.targets if isinstance(node, ast.Assign) else []
    if isinstance(node, ast.AnnAssign):
        targets = [node.target]
    return [t.id for t in targets if isinstance(t, ast.Name)]


def _imports(tree: ast.Module) -> list[str]:
    found: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            found |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            found.add(n.module.split(".")[0])
    return sorted(found)


def parse(text: str) -> dict[str, Any] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    symbols: list[dict[str, Any]] = []
    for node in tree.body:
        if isinstance(node, DEFS):
            symbols.append(_symbol(node, node.name, node.name))
            inner = node.body if isinstance(node, ast.ClassDef) else []
            symbols += [
                _symbol(m, f"{node.name}.{m.name}", m.name) for m in inner if isinstance(m, DEFS)
            ]
        else:
            symbols += [_symbol(node, name, name) for name in _assigned(node)]
    return {"imports": _imports(tree), "symbols": symbols}


def declared(root: pathlib.Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for requirement, where in python_probe.declared(root).items():
        m = re.match(r"[A-Za-z0-9][\w.-]*", requirement)
        if m:
            out.setdefault(m.group(0).lower().replace("_", "-"), where)
    return out
