"""The environment of an agent run (the `claude -p` process and every shell it starts).

Three things differ from the environment framegate itself runs in:

- `FRAMEGATE_AGENT=<role>` marks the agent's hooks as part of this run (hooks/__init__.py).
- The language adapter's `agent_env()`: for Python the project interpreter's folder first on
  PATH (and VIRTUAL_ENV for a venv), so `python`, `pytest`, `ruff`, `black` in the agent's
  shell are the ones the gates use. Without it `python` was the machine's global interpreter,
  which has no framegate pytest plugin (`unrecognized arguments: --req`), and the agent tested
  in another environment than the gates.
- `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`: no per-project auto-memory of the user's chats
  (`~/.claude/projects/<repo>/memory/`). An agent works from the spec, the code and the run
  files only; a retro agent had quoted notes of an earlier chat and tried to write there.
  Probed live (docs/claude-cli-notes.md): the memory is gone, the plugin's hooks and
  `--allowedTools` still work. The user's global `~/.claude/CLAUDE.md` is still loaded (no
  switch found that keeps a user-scope plugin's hooks).
"""

from __future__ import annotations

import os
import pathlib
import shutil
from collections.abc import Mapping

from framegate import know
from framegate.adapters.base import LanguageAdapter
from framegate.hooks import AGENT_ENV

#: switches Claude Code's auto-memory off for the process (read and write)
NO_MEMORY_ENV = "CLAUDE_CODE_DISABLE_AUTO_MEMORY"
#: "0": the agents start without the user's MCP servers (`framegate replay --no-mcp` sets it)
MCP_ENV = "FRAMEGATE_AGENT_MCP"


def mcp_args(env: Mapping[str, str] | None = None) -> list[str]:
    off = (os.environ if env is None else env).get(MCP_ENV, "").strip() == "0"
    return ["--strict-mcp-config"] if off else []


def build(
    adapter: LanguageAdapter, role: str, base: Mapping[str, str] | None = None, feature: str = ""
) -> dict[str, str]:
    """The whole environment for one agent run of `role`."""
    env = dict(os.environ if base is None else base)
    env.update(adapter.agent_env())
    env[AGENT_ENV] = role
    env[NO_MEMORY_ENV] = "1"
    env[know.ENV] = feature
    return env


def which(name: str, adapter: LanguageAdapter) -> pathlib.Path | None:
    """What `name` resolves to in an agent's shell (None = not on its PATH)."""
    path = adapter.agent_env().get("PATH", os.environ.get("PATH", ""))
    found = shutil.which(name, path=path)
    return pathlib.Path(found) if found else None
