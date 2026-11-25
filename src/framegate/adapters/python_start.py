from __future__ import annotations

import os
import pathlib
from collections.abc import Sequence

from framegate.adapters import base
from framegate.adapters.base import LanguageAdapter, incomplete_reason, parse_junit
from framegate.adapters.python import PYTEST_INCOMPLETE, PythonAdapter

PASSED, FAILED, ABSENT = "passed", "failed", "absent"
#: pytest's usage errors for a test id it cannot collect -> what outcomes_at says of the test
NOT_COLLECTED = {
    "not found: ": ABSENT,
    "found no collectors for ": "its file does not load there",
}
OUTCOMES = {"passed": PASSED, "failed": FAILED, "error": FAILED}


def node_id(tree: pathlib.Path, case_name: str) -> str:
    cls, _, test = case_name.rpartition("::")
    parts = (cls or test).split(".")
    for i in range(len(parts), 0, -1):
        rel = "/".join(parts[:i]) + ".py"
        if (tree / rel).is_file():
            return "::".join([rel, *parts[i:], *([test] if cls else [])])
    return ""


def outcomes_at(
    adapter: LanguageAdapter, tree: pathlib.Path, names: Sequence[str], timeout: float
) -> dict[str, str] | None:
    if not isinstance(adapter, PythonAdapter):
        return None
    ids = {n: node_id(tree, n) for n in names}
    out = {n: ABSENT for n, node in ids.items() if not node}
    junit = adapter.cfg.out_dir / "red_at_start.xml"
    junit.parent.mkdir(parents=True, exist_ok=True)
    roots = [*(str(tree / r) for r in adapter.cfg.src_roots), str(tree)]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(roots)}
    cmd = [adapter.python, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    cmd += ["--continue-on-collection-errors", f"--junitxml={junit}", *adapter.pytest_args]
    for _ in range(3):
        todo = {n: node for n, node in ids.items() if n not in out}
        if not todo:
            break
        junit.unlink(missing_ok=True)
        code, text = base.run_command([*cmd, *todo.values()], tree, env=env, timeout=timeout)
        lines = [x.strip().replace("\\", "/") for x in text.splitlines()]
        gone = {
            n: said
            for n, node in todo.items()
            for mark, said in NOT_COLLECTED.items()
            if any(mark in x and x.endswith(node) for x in lines)
        }
        if code == 4 and gone:
            out.update(gone)
            continue
        why = incomplete_reason(code, text, timeout) or PYTEST_INCOMPLETE.get(code, "")
        cases = {c.name: c.outcome for c in parse_junit(junit)} if junit.is_file() else {}
        for n in todo:
            was = cases.get(n, "")
            out[n] = OUTCOMES.get(was) or why or (f"{was} there" if was else "did not run there")
    junit.unlink(missing_ok=True)
    return out
