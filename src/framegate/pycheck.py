from __future__ import annotations

import ast
import pathlib
from collections.abc import Sequence
from typing import Any


def _shape(text: str) -> str:
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
            node.value = ""
    return ast.dump(tree)


def code_stamp(text: str) -> str:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return text
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.walk(tree):
        if isinstance(node, owners) and ast.get_docstring(node, clean=False) is not None:
            node.body = node.body[1:] or [ast.Pass()]
    return ast.dump(tree)


def same_python(one: str, other: str) -> bool:
    try:
        want = _shape(other)
    except (SyntaxError, ValueError):
        return True
    try:
        return _shape(one) == want
    except (SyntaxError, ValueError):
        return False


def node_id(root: pathlib.Path, name: str) -> str:
    where, _, test = name.partition("::")
    parts = where.split(".")
    for n in range(len(parts), 0, -1):
        rel = "/".join(parts[:n]) + ".py"
        if (root / rel).is_file():
            return "::".join([rel, *parts[n:], test])
    return ""


def also_args(root: pathlib.Path, also: Sequence[str], skip: Sequence[str]) -> list[str]:
    ids = [i for i in (node_id(root, s) for s in skip) if i]
    return [*also, *(a for i in ids for a in ("--deselect", i)), "--cov-append"]


def also_cover(adapter: Any, scope: Any, xml: pathlib.Path, first: Sequence[str]) -> str:
    from framegate.adapters.base import incomplete_reason, run_command

    if not xml.is_file():
        return "coverage file missing"
    if scope is None or not scope.also:
        return ""
    cmd = [adapter.python, "-m", "pytest", "-q", "-p", "no:cacheprovider", *adapter.pytest_args]
    cov = [a for a in first if a.startswith("--cov")]
    cmd += [*also_args(adapter.root, scope.also, scope.skip), *cov]
    timeout = adapter.cfg.coverage_timeout
    code, out = run_command(cmd, adapter.root, env=adapter._coverage_env(), timeout=timeout)
    if code in (2, 3):
        return f"the run of the existing tests ended early (pytest exit {code})"
    return incomplete_reason(code, out, timeout)
