from __future__ import annotations

import pytest

from conftest import DemoRepo
from framegate import auto_final, risk, risk_review
from framegate.config import load_config

LOW = risk.Assessment(risk.LOW)


def test_the_brief_offers_the_switch_once_the_record_is_met(demo_repo: DemoRepo) -> None:
    cfg = load_config(demo_repo.root)
    assert risk.brief_line(cfg, LOW).endswith(auto_final.OFFER)
    held = risk.Assessment(risk.LOW, blocked=["2 past final gate(s) ... (needs 5)"])
    assert "framegate auto" not in risk.brief_line(cfg, held)
    assert "framegate auto" not in risk.brief_line(cfg, risk.Assessment(risk.ELEVATED, ["x"]))


@pytest.mark.parametrize("mode", ["on", "off"])
def test_a_decided_project_is_not_offered_again(demo_repo: DemoRepo, mode: str) -> None:
    assert demo_repo.af("auto", mode) == 0
    cfg = load_config(demo_repo.root)
    assert cfg.final_gate == auto_final.MODES[mode]
    assert "framegate auto" not in risk.brief_line(cfg, LOW)


def test_auto_on_waits_for_the_task_in_progress(
    demo_repo: DemoRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    r = demo_repo
    assert r.af("approve-spec", "demo") == 0
    assert r.af("auto", "on") == 1
    assert "demo is in progress" in capsys.readouterr().out
    assert load_config(r.root).final_gate == "human"
    assert r.af("auto", "off") == 0


def test_the_state_names_what_the_record_still_needs(
    demo_repo: DemoRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    r = demo_repo
    assert r.af("auto") == 0
    out = capsys.readouterr().out
    assert "Low-risk final gates without you: off. Track record not met: 0 past" in out
    r.add_toml("[risk]\nmin_agreed = 0\n")
    cfg = load_config(r.root)
    want = "Low-risk final gates without you: off (switch on: framegate auto on). Track record met."
    assert risk_review.lines(cfg)[-1] == auto_final.record_line(cfg) == want
