# framegate

Build features with Claude Code agents, test-first, inside checks they cannot switch off. You
are the manager: you write the requirements and make two decisions per feature, **spec OK**
and **result OK**, each from a short brief in plain words (the detailed files are there on
request).

```
spec (you) -> tests -> code -> review -> final gate (you) -> retro -> done
```

## Install (once per machine)

```
claude plugin marketplace add Dunganh98/framegate
claude plugin install framegate@framegate
```

That is all: `/framegate:setup` in a repository installs the `framegate` command (with
[uv](https://docs.astral.sh/uv/), from this repository's release tag) and what the project's
environment needs. You need read access to this repository and git credentials for it on the
machine.

Working on framegate itself, from a clone:

```
uv tool install --editable <path-to-framegate>
claude plugin marketplace add <path-to-framegate>
claude plugin install framegate@framegate
```

Release: one version for the CLI and the plugin (`pyproject.toml`, `src/framegate/__init__.py`,
`plugin/.claude-plugin/plugin.json`, the setup skill), then `git tag v<version>` and push the tag.

## Use

1. **Set up the repo (once):** in Claude Code run `/framegate:setup`. It runs two
   commands: `framegate setup --plan` installs the tools the workflow needs and prints one
   table of what it found (interpreter, test / lint / format commands, folders, branch,
   project rule checks, mutation testing) for you to confirm with "ok" or a correction;
   `framegate setup --apply` writes the config and runs all tests once to check the setup.
   The chat then writes the project facts and the code map. A few minutes. Commit the files
   it lists.
2. **Start a feature:** `/framegate:feature <name>`, describe what you want, answer the few
   questions (each has a default), check the spec brief, then say **"spec OK"**.
3. **Wait:** the agents run in the background; the chat shows progress and cost. If a step
   fails the same way twice, a diagnosis agent finds the cause: a code fix is retried at
   once, a test or spec fix waits for you at the final gate. If only a step's tests are
   wrong, its code is kept as provisional and later steps build on it; you decide about
   the proposed test fixes at the final gate in one reply.
4. **Final gate:** read the brief (~20 lines: the steps and how each went, struggles, numbers, what is
   proven and what to check by hand, the decisions made for you, and only the real decisions as
   questions), then reply **"ok"** (takes every default of the numbered questions, which changes
   nothing and approves the result as it stands; an item marked "No default: choose." needs
   your choice), **"no retro"**, or answer questions by number (only the affected work
   is redone).
5. **Done:** pick the retro proposals and facts by number (the proposals go to the retro
   backlog, `framegate backlog`, so none is lost and repeats are counted), create the PR if
   you want.

A bug or a refactor runs the same way with another first proof: `/framegate:bugfix <name>`
(the tests must fail on today's code, for the reported reason, before anything is fixed) and
`/framegate:refactor <name>` (the tests must pass on today's code and after every step).

Chat closed? `/framegate:resume <name>`. Overview: `/framegate:status`.

## Commands

In the chat:

| Command | Does |
|---|---|
| `/framegate:setup` | set up framegate in this repo |
| `/framegate:feature <name>` | build a feature, start to finish |
| `/framegate:bugfix <name>` | fix a bug: first a test that fails because of it |
| `/framegate:refactor <name>` | restructure code: first tests that pin what it does today |
| `/framegate:pipeline <name>` | make the deploy / CI changes a task left to do, or one of their own |
| `/framegate:resume [name]` | reconnect the chat to a feature |
| `/framegate:status [name]` | show where features stand |

In a terminal (the chat runs these for you):

| Command | Does |
|---|---|
| `framegate setup --plan` / `--apply` | the setup as two commands: the confirmation table, then the config and the setup check |
| `framegate install-tools` | install what the workflow needs into the project's environment (`setup --plan` does this first) |
| `framegate probe` | the project facts in seconds: interpreter, test / lint / format commands and whether each tool answers (the setup table is built from them) |
| `framegate doctor` | check the setup (no agents, no cost) |
| `framegate update` / `/framegate:update` | bring the command-line tool and the project's workflow tools to the installed plugin's version, at any time |
| `framegate preflight <name>` | the start check every feature begins with: plugin, CLI and the project's workflow tools at one version |
| `framegate run <name>` | continue a feature until it needs you |
| `framegate status <name>` | show its state |
| `framegate approve <name>` | accept the waiting gate |
| `framegate answer <name>` | apply your answers from `out/<name>/answers.md` |
| `framegate publish <name>` | a repository a team shares (`[git] state_branch`): push a branch with the product only for the pull request, and framegate's own files to their state branch |
| `framegate cleanup <name>` | delete the run files after DONE |
| `framegate stats [name]` | what the features cost: money, agent and check time, final-gate runs, escaped defects; `--risk`: the risk rating next to your final-gate decisions |
| `framegate auto [on\|off]` | low-risk final gates without you: switch it on or off, or see what the track record still needs |
| `framegate defect <name> --what "..."` | log a bug found after a task was accepted, against that task |
| `framegate backlog` | the retro proposals you accepted and what became of them |

All commands and options: `framegate --help` and [docs/reference.md](docs/reference.md).

Coming from agentflow (the old name)? [docs/migrate-from-agentflow.md](docs/migrate-from-agentflow.md).

## Docs

- [docs/reference.md](docs/reference.md): phases, gates, every command, config, retro, hooks
- [docs/plugin.md](docs/plugin.md): the Claude Code plugin
- [docs/adapters.md](docs/adapters.md): languages (Python, .NET, generic for any other)
- [docs/plan.md](docs/plan.md): the plan (purpose, principles, status, roadmap)
- [docs/decisions.md](docs/decisions.md): standing decisions, one line each
- [docs/replay.md](docs/replay.md): `framegate replay`, real commits as measured tasks

## Development

```
uv sync
uv run pytest          # everyday run: leaves out the long whole-workflow tests (tests/durations.json)
uv run pytest -m "not slow"   # before a release: all tests with the fake claude (no API calls); 3 min to 45 min by machine
uv run pytest -m slow  # real toolchains: .NET e2e (dotnet SDK) ~1.5 min, mutmut via WSL ~15 s
uv run pytest -m "slow or not slow"   # everything
uv run ruff check src tests ; uv run ruff format --check src tests ; uv run mypy
```
