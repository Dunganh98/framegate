from __future__ import annotations

import pathlib

import pytest

from conftest import git, init_git
from framegate import decisions, gate_items, knowledge, project_knowledge
from framegate.config import parse_config

PROPOSALS = "## Project knowledge\n- K1 [Tools]: no scan\n- K2 [Seeds]: find seeds with `scan`\n"
ASKED = "[test writer] Should add() accept floats? A: no (default) / B: yes"


def repo(tmp_path: pathlib.Path) -> pathlib.Path:
    init_git(tmp_path)
    (tmp_path / ".gitignore").write_text("out/\n", encoding="utf-8")
    (tmp_path / ".framegate").mkdir()
    (tmp_path / ".framegate/project.md").write_text("# Project knowledge\n- by hand\n", "utf-8")
    (tmp_path / "out/f").mkdir(parents=True)
    (tmp_path / "out/f/retro_proposals.md").write_text(PROPOSALS, encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "start")
    return tmp_path


def test_retro_facts_answers_and_decisions_are_kept_as_records(tmp_path: pathlib.Path) -> None:
    cfg = parse_config(repo(tmp_path), {})
    decisions.add(cfg, "f", "default", "page size is 50", spec_ids=["FT-R-001"])
    decisions.add(cfg, "f", "name", "no source yet")
    decisions.answer(cfg, "f", "D1", "keep 50")
    gate_items.settle(cfg, "f", "1", [{"n": 2, "asked": ASKED, "a": "B: yes", "option": "B"}])
    listed = project_knowledge.learn(cfg, "f", [])
    assert listed.splitlines() == [
        "To keep as project knowledge (framegate learn f <id> ...):",
        "- K1 [Tools] no scan",
        "- K2 [Seeds] find seeds with `scan`",
        "- D1 decision [req:FT-R-001] default: page size is 50 (answer keep 50)",
        "- A1.2 answer []: B: yes (answer)",
    ]
    with pytest.raises(ValueError, match="Pick from K1, K2, D1, A1.2 .*unknown: K9, D2"):
        project_knowledge.learn(cfg, "f", ["K9", "D2"])
    said = project_knowledge.learn(cfg, "f", ["k2,a1.2", "D1"])
    assert said == (
        "Added K2, A1.2, D1 to .framegate/knowledge.jsonl (committed, tagged knowledge-update/f)."
    )
    assert (
        git(tmp_path, "log", "-1", "--format=%s").strip() == "f: project knowledge (K2, A1.2, D1)"
    )
    rows = project_knowledge.read(cfg)
    assert [(r.id, r.kind, r.data["origin"], r.data["was"]) for r in rows] == [
        ("P1", "repo fact", "retro", "K2"),
        ("P2", "answer", "answer", "A1.2"),
        ("P3", "decision", "answer", "D1"),
    ]
    project_knowledge.learn(cfg, "f", ["all"])  # K2 again: not twice
    assert [r.id for r in project_knowledge.read(cfg)] == ["P1", "P2", "P3", "P4"]
    assert project_knowledge.text(cfg, 300).splitlines() == [
        "# Project knowledge",
        "- by hand",
        "",
        "## Learned in earlier tasks (.framegate/knowledge.jsonl; the human kept each one)",
        "- P1 [Seeds] find seeds with `scan` (f)",
        "- P2 asked: Should add() accept floats? Answer: B: yes (f)",
        "- P3 [default] page size is 50 (f)",
        "- P4 [Tools] no scan (f)",
    ]


def test_a_run_gets_all_only_the_setup_s_or_no_project_knowledge(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = parse_config(repo(tmp_path), {})
    monkeypatch.delenv(project_knowledge.ENV, raising=False)
    setup = knowledge.Record(knowledge.REPO, [], "Tools", "uv runs it", data={"origin": "setup"})
    project_knowledge.add(cfg, [setup])
    project_knowledge.learn(cfg, "f", ["K1"])
    assert project_knowledge.mode(cfg) == "all" and len(project_knowledge.given(cfg)) == 2
    (tmp_path / "framegate.toml").write_text('[project]\nlearned = "setup"\n', encoding="utf-8")
    assert [r.text for r in project_knowledge.given(cfg)] == ["uv runs it"]
    assert "- by hand" in project_knowledge.text(cfg, 300)
    assert "no scan" not in project_knowledge.text(cfg, 300)
    monkeypatch.setenv(project_knowledge.ENV, "none")
    assert project_knowledge.given(cfg) == [] and project_knowledge.text(cfg, 300) == ""
    monkeypatch.setenv(project_knowledge.ENV, "some")
    with pytest.raises(ValueError, match="must be one of all, setup, none"):
        project_knowledge.mode(cfg)
