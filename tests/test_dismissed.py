from __future__ import annotations

import pathlib

from framegate import defaults, dismissed
from framegate.orchestrator import ALWAYS_ASKED

REVIEW = """\
## Findings
- `test_other_horizons_build_a_message` — KAR-R-001 — **high** — `float(None)` raises.
- `test_none_stays_null` — KAR-R-002 — **low** — `str(None)` gives "None".
- `test_kept` — KAR-R-003 — **high** — wrong flag.
"""
DISMISSED = {"verdict": "DISMISSED", "reason": "the design calls the input undefined."}
RECORDS = [
    {"test": "tests.review.t::test_other_horizons_build_a_message", **DISMISSED},
    {"test": "tests.review.t::test_none_stays_null", **DISMISSED},
    {"test": "tests.review.t::test_kept", "verdict": "VALID", "reason": "R-003"},
]


def test_a_dismissed_high_finding_is_a_final_gate_question(tmp_path: pathlib.Path) -> None:
    assert dismissed.ask(tmp_path, RECORDS) == 0  # no review.md: no severity known
    (tmp_path / "review.md").write_text(REVIEW, encoding="utf-8")
    assert dismissed.ask(tmp_path, RECORDS) == 1
    (line,) = (tmp_path / "open_questions.md").read_text(encoding="utf-8").splitlines()
    assert line.startswith(
        "- [triage] The reviewer rated this finding high and the triage dismissed it against "
        "the spec: `test_other_horizons_build_a_message` — KAR-R-001 — **high** — "
    )
    assert "Triage: the design calls the input undefined. A: later: a follow-up task" in line
    assert dismissed.WHO in ALWAYS_ASKED  # the brief cannot leave it out
    assert defaults.defers_change(line)  # the default answer puts it on the deferred list
