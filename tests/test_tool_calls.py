from __future__ import annotations

import json

from conftest import DemoRepo
from framegate import retro, stats, tool_calls
from framegate.config import load_config
from framegate.orchestrator import Orchestrator


def line(kind: str, **block: object) -> str:
    return json.dumps({"type": kind, "message": {"content": [block]}})


STREAM = "\n".join(
    [
        line("assistant", type="tool_use", id="t1", name="Read", input={"file_path": "a.py"}),
        line("user", type="tool_result", tool_use_id="t1"),
        line("assistant", type="tool_use", id="t2", name="Bash", input={"command": "pytest"}),
        line("user", type="tool_result", tool_use_id="t2", is_error=True),
        line("assistant", type="text", text="done"),
        "not json",
    ]
)


def test_calls_of_a_stream_with_the_failed_ones() -> None:
    assert tool_calls.from_stream(STREAM) == [
        {"tool": "Read", "input": "a.py", "error": False},
        {"tool": "Bash", "input": "pytest", "error": True},
    ]
    assert tool_calls.from_stream('{"type": "result"}') == []


def test_record_writes_one_row_per_call_and_returns_the_counts(demo_repo: DemoRepo) -> None:
    cfg = load_config(demo_repo.root)
    assert tool_calls.record(cfg, "demo", STREAM, phase="IMPLEMENT", step="s1") == {
        "tools": {"Read": 1, "Bash": 1},
        "tool_errors": 1,
    }
    rows = (cfg.feature_out("demo") / tool_calls.FILE).read_text(encoding="utf-8").splitlines()
    last = json.loads(rows[1])
    assert (last["phase"], last["step"], last["tool"], last["error"]) == (
        "IMPLEMENT",
        "s1",
        "Bash",
        True,
    )
    assert tool_calls.record(cfg, "demo", "") == {}


def test_stats_and_retro_show_the_calls_per_phase() -> None:
    events = [
        {"kind": "agent_run", "phase": "TESTS", "tools": {"Read": 3}, "tool_errors": 0},
        {"kind": "agent_run", "phase": "IMPLEMENT", "tools": {"Bash": 2, "Edit": 5}},
        {"kind": "agent_run", "phase": "IMPLEMENT", "tools": {"Bash": 1}, "tool_errors": 1},
    ]
    want = [
        "Tool calls: 11 (1 failed)",
        "  TESTS: 3 (0 failed); Read 3",
        "  IMPLEMENT: 8 (1 failed); Edit 5, Bash 3",
    ]
    assert tool_calls.lines(events) == want
    assert stats.feature_stats("demo", events).quality == want
    text = retro.build("demo", events).text
    assert "## Tool calls (context)\n\nTool calls: 11 (1 failed)" in text
    assert "Tool calls" not in retro.build("demo", []).text


def test_an_agent_run_logs_its_tool_calls(demo_repo: DemoRepo) -> None:
    orch = Orchestrator(load_config(demo_repo.root))
    orch.run_agent_once("TESTS", "demo", "task")
    run = next(e for e in demo_repo.events() if e["kind"] == "agent_run")
    assert run["tools"] == {"Read": 2} and run["tool_errors"] == 0
    assert (orch.cfg.feature_out("demo") / tool_calls.FILE).is_file()
