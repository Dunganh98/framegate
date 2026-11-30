# Claude CLI notes (claude 2.1.319, checked 2026-11-09)

What the orchestrator relies on, and how it was verified. No real `claude -p` agent run was made
(cost); checks used `claude --help` and invocations that fail before any API call.

| Item | Result | How verified |
|---|---|---|
| `-p` / `--print` reads the prompt from stdin | Yes. With empty stdin: `Error: Input must be provided either through stdin or as a prompt argument when using --print` | `claude -p --output-format json < /dev/null` |
| `--append-system-prompt-file <path>` | **Exists** (not listed in `--help`, but named in the `--bare` help text as `--append-system-prompt[-file]`). A missing file gives `Error: Append system prompt file not found: <path>`; an unknown flag gives `error: unknown option` | `claude -p --append-system-prompt-file ./nonexistent.md < /dev/null` vs. `claude -p --bogus-flag` |
| `--append-system-prompt <text>` | Listed. Not used: the role text goes through the file variant (no multi-line text and no 32k command-line limit on Windows) | `--help` |
| `--allowedTools` rule syntax | `--allowedTools, --allowed-tools <tools...>`: "Comma or space-separated list of tool names to allow (e.g. "Bash(git *) Edit")". framegate passes **one** comma-joined argument and uses the space form `Bash(<prefix> *)` (the guide's `Bash(cmd:*)` is the older prefix syntax) | `--help` |
| `--permission-mode` | Choices: `acceptEdits`, `auto`, `bypassPermissions`, `manual`, `dontAsk`, `plan`. Default used: `acceptEdits` (`[agents] permission_mode`) | `--help` |
| `--permission-prompts` | New: `host` (default) or `none` (anything that would prompt is denied). Not passed | `--help` |
| `--max-turns <turns>` | **Hidden** (not in `--help`) but accepted: `--max-turns notanumber` -> `error: option '--max-turns <turns>' argument 'notanumber' is invalid. must be a number`; `--max-turns 3` reaches the stdin check. What it counts: see "Turns" below | `claude -p --max-turns ... < /dev/null` |
| `--max-budget-usd <amount>` | Listed ("only works with --print"). Checked after each API turn, so the final cost can pass the cap by one turn. Hit: `is_error: true`, `subtype: "error_max_budget_usd"`, `terminal_reason: "budget_exhausted"`, `errors: ["Reached maximum budget ($0.004)"]`, no `result` | Probe 2026-11-10 (claude 2.1.321, `--model haiku`, cap $0.004: stopped at $0.0045 after 5 API turns) |
| `--output-format stream-json` | Needs `--verbose` with `-p`. One JSON message per line: `system` (init, hooks), `assistant` (one line **per content block**; the blocks of one API turn share `message.id`), `user` (tool results), `rate_limit_event`, and the `result` object last (same fields as `json`) | Probe 2026-11-10 |
| `--output-format json` | Choices `text`, `json`, `stream-json`. The fields read (`is_error`, `result`, `total_cost_usd`, `num_turns`) are the documented result-message fields; **not verified by a live run**. Unparseable output is recorded as an error result | `--help`; docs |
| `--bare` | Skips hooks and plugins (and CLAUDE.md discovery, OAuth). **Never passed**: it would disable the phase lock and the Stop hook | `--help`; plugin agent's docs check (docs/plugin.md) |
| Hooks in `-p` mode | Fire (per the hooks/headless docs, checked by the plugin agent) | docs/plugin.md |
| Windows `.cmd` shim | `shutil.which("claude")` resolves the npm `claude.cmd` shim (here `C:\Users\D.Anh\AppData\Roaming\npm\claude`). Arguments contain spaces, `*`, `(`, `)` and `,` but no `%`, `^`, `&`, `|`, `"`, so cmd.exe passes them through when quoted. The prompt never goes on the command line. A native `claude.exe` (`claude install`) avoids cmd.exe entirely | `which claude` |

## Reference folders: `--add-dir` (probes 2026-11-13, claude 2.1.323, Windows 11, `--model haiku`)

Six headless runs (`claude -p --permission-mode acceptEdits --output-format json`, about 1.5
cents in total) in a temp folder `work/`, asked to Read / Glob / Grep / Write in a sibling
folder `ref/` by absolute path. No permission rules in the user settings; rows 3-6 ran
without the parent session's `CLAUDE*` environment variables.

| `--allowedTools` | Extra arguments | Read / Glob / Grep in `ref/` | Write in `ref/` |
|---|---|---|---|
| `Read,Grep,Glob` | none | Read allowed (Glob / Grep not asked) | **denied** (`permission_denials`) |
| `Read,Grep,Glob` | `--add-dir <ref>` | Read allowed | **allowed**, the file was written |
| `Read,Grep,Glob,Write,Edit` | none | all allowed | **allowed** |
| `Read,Grep,Glob,Write,Edit` | `--add-dir <ref>` | all allowed | **allowed** |
| `Read,Grep,Glob,Write,Edit` | `--add-dir <ref> --disallowedTools "Edit(//c/.../ref/**)"` | all allowed | **denied** |
| as above, `ref` named `ref dir - x, y` | the same two, each one argument | all allowed | **denied** |

What follows:

- A bare tool name in `--allowedTools` (`Read`, `Write`) allows that tool for **every path**,
  not only the working directory. framegate passes bare `Read`, `Grep`, `Glob`, so a headless
  agent can read a sibling repository by absolute path with or without `--add-dir`. The
  expectation "it cannot without the flag" was **wrong** in this setup. What the agents of the
  first port run lacked was the path and the instruction (and `ls` / `cat` in a shell are
  denied): the orientation block now gives both.
- `--add-dir` makes the folder a working directory. With `acceptEdits` that also **auto-accepts
  edits there** (row 2), so the flag alone makes a reference writable, not read-only.
- A deny rule wins over both: `Edit(//<absolute path>/**)` (`//` = absolute; a Windows drive is
  `/c/...`) denies Write and Edit under the folder. framegate passes `--add-dir` (the folder is
  then a working directory whatever a project's own `[phases.<P>] tools` or permission
  settings allow) **and** the deny rule, each folder / rule as its own argument (paths with
  spaces and commas arrived intact). The PreToolUse write guard blocks writes outside the
  repository on top (unit-tested, not part of these probes).
- Not checked: a shell command that writes into a reference (the agents' shell rules allow
  only the test and lint commands); NotebookEdit; Linux / macOS path forms (`Edit(//home/...)`
  follows the documented rule syntax, **not verified live**); a real framegate agent run with
  these arguments (the tests use the fake claude).

## Agents without the chat's memory, with the project's Python (probes 2026-11-14, claude 2.1.325, Windows 11, `--model haiku`)

Why: on a real run the headless RETRO agent quoted Claude Code's per-project auto-memory
(`~/.claude/projects/<repo>/memory/MEMORY.md`, notes of earlier chats) and tried to write
there, and the agents' `python` was the machine's global interpreter, not the project's.

Setup: a temp project (framegate.toml, a `CLAUDE.md` with a "project codeword"), a planted
`MEMORY.md` with a "memory codeword" in that project's memory folder; the user's global
`~/.claude/CLAUDE.md` names an MCP server. Each run (`claude -p --permission-mode acceptEdits
--allowedTools Read --output-format json`, without the parent session's `CLAUDE*` variables)
was asked for both codewords and whether its instructions name that server. The framegate
plugin was installed at **user** scope. About 3 cents in total.

| Switch | Auto-memory | Project CLAUDE.md | Global CLAUDE.md | Plugin hooks |
|---|---|---|---|---|
| none | **loaded** (codeword quoted) | loaded | loaded | fire |
| env `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` | **not loaded** (2 runs) | loaded | loaded | **fire**: a Write to `tests/` in phase IMPLEMENT with `FRAMEGATE_AGENT` set was blocked by the PreToolUse guard, and the Stop hook ran |
| `--settings '{"autoMemoryEnabled": false}'` | not loaded | loaded | loaded | not probed |
| the same + `"claudeMdExcludes": ["<abs path>"]` or `["**/.claude/CLAUDE.md"]` (settings file) | not loaded | loaded | **still loaded** | not probed |
| `--setting-sources project,local` | **still loaded** | loaded | not loaded | **gone**: the same Write was written (the user-scope plugin is enabled in the user settings) |
| `--bare` | (help text: skips auto-memory, CLAUDE.md, **hooks and plugins**) | | | not usable |

What follows:

- framegate starts every agent with `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`
  (`src/framegate/agent_env.py`). With it `--allowedTools` still decides: with only `Read`
  allowed, a PowerShell call landed in `permission_denials` and the Read ran; with
  `PowerShell(python *)` allowed, the `python` call ran.
- `--setting-sources` is **never** passed: it drops the user settings and with them a
  user-scope plugin, so the write guard and the Stop hook would be gone, and the memory
  would still be there.
- The user's global `~/.claude/CLAUDE.md` still reaches the agents: no switch was found that
  drops it and keeps the hooks. Not mitigated (the role prompts are unchanged).
- `PATH`: a run started with a venv's `Scripts` folder first on `PATH` (and `VIRTUAL_ENV`)
  printed that venv's interpreter for `python -c "import sys; print(sys.executable)"` in
  the PowerShell tool; without it `python` is the first one on the user's PATH (here the
  global Python 3.11). So the environment framegate passes to `claude` reaches the agent's
  shells. The probe session had no Bash tool ("Git Bash wasn't found" without the parent
  session's variables), so Git Bash was **not probed**; it inherits the process environment
  too, but a profile script that rewrites PATH could come first there.
- A skill's load command (`` !`cmd` ``) that exits non-zero aborts the skill: "Shell command
  failed for pattern ...", 0 turns. Seen with `` !`framegate preflight ...` `` against the
  0.9.0 tool; the skills therefore run the start check as their first tool call
  (docs/plugin.md).

## Orchestrator invocation

```
<claude> -p --append-system-prompt-file out/<f>/prompts/<role>.system.md
         --allowedTools "<rule>,<rule>,..." --permission-mode acceptEdits
         --max-turns <cap of the phase> --output-format stream-json --verbose
         [--max-budget-usd <cap of the phase>]   (task on stdin)
         [--add-dir <reference>... --disallowedTools "Edit(//<reference>/**)"...]
```

Environment: framegate's own plus `FRAMEGATE_AGENT=<role>`, the adapter's `agent_env()`
(python: the project interpreter's folder first on `PATH`, `VIRTUAL_ENV`) and
`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` (`src/framegate/agent_env.py`).

`<claude>` = `[agents] claude` (default `claude`) or env `FRAMEGATE_CLAUDE`; a `.py` path is run
with the current interpreter (used by the tests' fake claude). Each run's task prompt and raw
output are saved to `out/runs/<stamp>-<feature>-<phase>.prompt.md` / `.json` (the result object
+ `api_turns`) / `.stream.jsonl` (the whole message stream, for debugging). The process starts
in its own process group and, on Windows, suspended in a kill-on-close job object, then resumed
(`procs.popen(job=True)`): `claude.cmd` -> cmd.exe -> node would otherwise spawn before the
assignment. From the result: `permission_denials` -> `permission_denials` event + retro D items;
`subtype: "error_max_turns"` (or `terminal_reason: "max_turns"`) -> `max_turns` event,
`subtype: "error_max_budget_usd"` (or `terminal_reason: "budget_exhausted"`) -> `max_budget`
event; both take the cap handling (docs/reference.md).

## Turns: `--max-turns` vs `num_turns`

`--max-turns N` caps the **API round trips** (assistant messages). The result's `num_turns`
counts **messages on the user side**: the prompt + one per tool result, so parallel tool calls
inflate it. Evidence: a live RETRO on a .NET project (`--max-turns 30`) reported `num_turns` 46 and ended
`success`; its transcript has 23 distinct assistant message ids (23 round trips <= 30) and 45 tool
results (+ 1 prompt = 46). Probe (claude 2.1.321, haiku, 8 sequential `echo` calls,
`--max-turns 3`): stopped with `error_max_turns` after 3 round trips, `num_turns` 4. So the cap
worked; only the reading of `num_turns` as turns was wrong. framegate now reads the message stream
(`--output-format stream-json --verbose`) and logs `turns` = distinct assistant message ids (what
the cap counts) next to `messages` = `num_turns`; the phase table shows `turns`.

## Verified in a live smoke run on a .NET project (2026-11-09, claude 2.1.319, Windows 11)

| Item | Result |
|---|---|
| JSON result fields | `is_error`, `result`, `total_cost_usd`, `num_turns`, `session_id`, `permission_denials` (tool name + input of every denied call) all present |
| `--max-turns` hit | `is_error: true`, `subtype: "error_max_turns"`, `terminal_reason: "max_turns"`, no `result` field |
| Multi-line task via stdin through the npm `.cmd` shim | Arrives intact (agent echoed three lines verbatim) |
| Plugin hooks in `claude -p` (local-scope install) | PreToolUse blocks (`PreToolUse:Write hook error: ... [IMPLEMENT] Blocked write to tests/...`); Stop blocks on red tests (`Stop hook feedback: ... Tests are still failing`), then the agent continues |
| Shell tool on Windows | Agents use the **PowerShell** tool as often as Bash. `Bash(...)` rules don't cover it; `PowerShell(<prefix> *)` rules do (framegate now emits both). `cd ... &&`, `;` chains and PATH prefixes are denied |
| Project CLAUDE.md | Loaded in every headless run; the project's "read HANDOVER.md first" was not followed (0 reads in 9 runs) |

Still open: whether `Bash(python -m pytest *)` matches the bare command without arguments.
