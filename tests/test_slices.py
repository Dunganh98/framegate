from __future__ import annotations

import pathlib

from framegate import decisions, knowledge, slices
from test_checks import adapter_for, write


def test_a_task_text_gets_the_task_s_records_and_a_judge_the_users_of_new_names(
    tmp_path: pathlib.Path,
) -> None:
    write(tmp_path, "src/pkg/a.py", "def scale(x):\n    return x * 2\n")
    write(
        tmp_path,
        "src/pkg/b.py",
        "from pkg.a import scale\n\n\ndef twice(x):\n    return scale(x)\n",
    )
    write(
        tmp_path,
        "tests/test_a.py",
        "from pkg.a import scale\n\n\ndef test_scale():\n    scale(1)\n",
    )
    adapter = adapter_for(tmp_path, {"paths": {"src": "src"}})
    assert slices.text(adapter, "f", "REVIEW") == ""
    decisions.add(adapter.cfg, "f", "default", "the factor is 2", "answer", "keep", ["FT-R-001"])
    node = knowledge.Record(
        knowledge.REPO, ["code:src/pkg/a.py::scale"], knowledge.IS, data={"new": "1"}
    )
    knowledge.replace(adapter.cfg, "f", (knowledge.REPO,), [node])
    writer = slices.text(adapter, "f", "IMPLEMENT")
    assert writer == (
        "\n\n## Recorded for this task (the user's answers and the decisions; they stand)\n"
        "- D1 decision [req:FT-R-001] default: the factor is 2 (answer keep)"
    )
    judge = slices.text(adapter, "f", "REVIEW")
    assert judge.startswith(writer + "\n\n## Who uses the task's new names (framegate's index")
    assert judge.endswith(
        "\n- `src/pkg/a.py::scale`: used by src/pkg/b.py::twice; tests: tests/test_a.py::test_scale"
    )
