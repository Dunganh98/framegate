from __future__ import annotations

import json

import pytest
from tests.conftest import DemoRepo

from framegate import seen
from framegate.config import load_config


@pytest.fixture
def chat(demo_repo: DemoRepo, monkeypatch: pytest.MonkeyPatch) -> DemoRepo:
    monkeypatch.setenv(seen.CHAT_ENV, "1")
    monkeypatch.delenv("FRAMEGATE_AGENT", raising=False)
    return demo_repo


def user_message(repo: DemoRepo) -> None:
    assert seen.evaluate(json.dumps({"cwd": str(repo.root)})) == (0, "")


def edit_spec(repo: DemoRepo) -> None:
    path = load_config(repo.root).spec_dir("demo") / "design.md"
    path.write_text(path.read_text(encoding="utf-8") + "\nOne more line.\n", encoding="utf-8")


def test_approval_refused_for_a_spec_changed_after_the_users_message(
    chat: DemoRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    user_message(chat)
    edit_spec(chat)
    assert chat.af("approve-spec", "demo") == 1
    assert chat.af("approve-spec", "demo", "--force") == 1
    err = capsys.readouterr().err
    assert "changed after the user's last message (specs/demo/: design.md)" in err
    assert "Show the changed brief sections, ask again" in err
    assert (chat.root / ".phase").exists()
    user_message(chat)
    assert chat.af("approve-spec", "demo") == 0


def test_approval_accepted_for_the_spec_the_user_saw(chat: DemoRepo) -> None:
    user_message(chat)
    assert chat.af("approve-spec", "demo") == 0


def test_spec_written_after_the_users_message_is_refused(chat: DemoRepo) -> None:
    seen.marker(load_config(chat.root)).write_text("{}", encoding="utf-8")
    assert chat.af("approve-spec", "demo") == 1


def test_no_marker_no_check(chat: DemoRepo) -> None:
    edit_spec(chat)
    assert chat.af("approve-spec", "demo") == 0


def test_a_call_outside_the_chat_is_not_checked(
    chat: DemoRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_message(chat)
    edit_spec(chat)
    monkeypatch.delenv(seen.CHAT_ENV)
    assert chat.af("approve-spec", "demo") == 0


def test_an_agents_prompt_is_not_the_users_message(
    chat: DemoRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FRAMEGATE_AGENT", "implement")
    user_message(chat)
    assert not seen.marker(load_config(chat.root)).exists()
