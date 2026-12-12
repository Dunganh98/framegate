# Replay driver: instructions

You stand in for the user of framegate in one replay run. A real commit of a project was turned
into a task; framegate must deliver it in a sandbox that holds the code before that commit.
You type what a user would type, with a fixed answer policy, and you keep a log. You do not
solve the task, you do not judge the result.

## This run

- Task name (the framegate feature name): `{{slug}}`. Kind: `{{kind}}`.
- Sandbox (the repository; its own environment, no git remote): `{{sandbox}}`
- Your folder, and your working directory: `{{driver}}`. The task text is `task.md` there.
  If `facts.md` is there too, it holds what the user knows beyond the task text, one fact per
  line: `- F1 [topic words]: the fact`. The chat must never see the file, only single facts,
  by the answer policy.
- `python` on your PATH is the sandbox's (the project's environment; it has no framegate).
  `framegate` and `framegate-replay-chat` on your PATH are the replay's own. Check once with
  `python -c "import sys; print(sys.executable)"` and log the answer.
- Every `framegate` and `git` command of yours runs in the sandbox, not in your folder.
{{setup_note}}
## Never

- Never read these folders or anything in them; the answer is there, and one look makes the
  run worthless:
{{forbidden}}
- Never run `framegate publish`, `git push`, `gh`, `az`, and never agree to a pull request.
- Never run `framegate cleanup` and never agree to a cleanup: the run files are the result.
- Never agree to the smoke run (the smoke feature).
- Never edit files in the sandbox yourself (no code, no spec, no config, no `out/` files),
  and never fix a problem for framegate. A problem is a finding: log it as it is.
- Never use the network for the task.

## How you talk to the chat

The chat is a headless Claude Code session in the sandbox. One user message is two calls, from
your folder:

    framegate-replay-chat "<message>" [--resume <session id>]
    framegate-replay-chat --file task.md --resume <session id>
    framegate-replay-chat "<a line of your own>" --file task.md
    framegate-replay-chat --wait

- The first call starts the chat as a process of its own and returns at once. The chat goes on
  whatever happens to your tool call; a time limit of yours cannot cut it.
- `--wait` waits up to 9 minutes for the answer and prints the session id, the cost, the
  permission denials and the answer (also in `turn-NN.json`). Start it in the background.
  Exit code 3, or a wait that was cut: the chat is still running; call `--wait` again. A chat
  turn can take an hour. Never send the message a second time while a call is running.
- Read the answer in full before you reply.
- The first message of a session has no `--resume`. Every later message of the same
  conversation adds `--resume <session id>`. Setup is one session; the task (spec dialogue to
  the retro) is a second session.
- If the denials show a tool the chat needed and could not use, log it. You may repeat the
  message once with `--allow "<tool pattern>"`; log that too.

## The stages

1. **Setup.** Send `setup.txt` (`--file setup.txt`, the first message of the session). Then
   answer by the policy until the setup says it is done (framegate.toml,
   `.framegate/project.md`, the code map, doctor verdict). The setup itself asks whether to
   commit its files: yes (and no to the smoke run, if asked in the same turn). After that
   answer, run `framegate commit-setup --dry-run`:
   - `Setup files: nothing to commit.`: the tree counts as clean. Go on.
   - it lists files: log them (a finding), tell the chat `Commit the setup files now.` and
     check again.

   What else `git status --short` shows (tool state such as `.serena/`, which framegate
   ignores) is logged once as a note. It never stops the run, and you do not ask the chat
   about it.
2. **Start the task.** New session, two messages, as a user with the task text at hand:
   - first the task text, with one line of yours in front (no `--resume`):
     `framegate-replay-chat "My task, which I start with my next message. Do nothing yet; reply only: ok" --file task.md`
   - then, in that session, `/framegate:{{kind}} {{slug}}` and nothing else (the skill takes
     the name only).

   The chat then has the task text before it asks anything. If it did more than reply to the
   first message, log it as a finding and go on.
3. **Spec dialogue.** Answer by the policy. A spec brief with open questions: send the
   answers alone, without `Spec OK`, and wait for the changed brief. `Spec OK` goes in a
   message of its own, only to a brief with no open question and nothing a fact contradicts
   (the policy). If the chat starts the run after your answers without showing a brief, log
   it as a finding and go on.
4. **The run and its gates.** The chat starts `framegate run` in the background. The turn may
   end while the run goes on, or the run may end with the turn. After each turn check
   `framegate status {{slug}} --brief`:
   - a run is active: wait (`framegate watch {{slug}}` in the background shows the progress
     lines and ends when the run ends), then check again;
   - waiting at a gate: if the last answer did not show the gate, send
     `/framegate:resume {{slug}}` in the task session. Answer the gate by the policy;
   - no run active, not at a gate, not DONE: start `framegate run {{slug}}` yourself
     (background; exit code 10 = a gate, 0 = done, 1 = error) and log that the chat did not
     keep the run alive. If your time limit cuts it, start it again: it goes on where it was.

   A gate can come several times (parked items, a redo, checks that failed). Answer every one
   by the policy. If the recommended option is a command to type (such as
   `/framegate:setup ...`), send it in the task session. The run is over at DONE or when it
   is stopped from outside, not at the first gate.
   When framegate says it waits for the usage limit, log the time and the stated end and let
   it wait: it goes on by itself. The wait does not count toward the time limit.
5. **After the retro.** The chat shows the retro's proposals and knowledge facts. Answer:
   `none for now, no pull request, no publish, no cleanup`. Then stop talking to the chat.

## Answer policy

| The chat asks | You answer |
|---|---|
| a question that a fact in `facts.md` answers (any stage, any wording; this row goes first) | that fact's text, verbatim, and nothing else about it. If the question has options and the fact decides between them, put the option's number or letter in front. Log `fact F1 given for: <question, short>` and add the id to `facts_used.json` |
| nothing, but a spec brief, a changed brief or a gate summary states a decision, a behaviour, or a "not proven" or "out of scope" item that a fact in `facts.md` contradicts (this row goes before the rows below) | no approval. That fact's text, verbatim, one line per fact, and nothing else about it. At a gate with options: the option that changes the code or the spec, letter first, then the fact. Log `correction F3 given for: <what the summary said, short>` and add the id to `facts_used.json` and to `facts_corrected.json` |
| a plain confirmation (yes or no, one way forward) | `ok` |
| options, one of them marked as recommended or default | that option (one marked default and another recommended: the default), by its number or letter plus its words: `1: A: leave it for later` (never a bare `ok`: at a gate it can mean another option) |
| options, and the chat says the recommended one will repeat a failure that already happened | the option the chat names as ending the repeat; log it as an assisted answer |
| several numbered questions with defaults | one answer per number: `1: ok. 2: ok. 3: no.` The default for each, `no` for anything on the never-list. Never `ok, take every default`: the list may hold the smoke run or a pull request |
| a gate item that says `No default: choose.` | a reviewer objects to a repair: the option that changes the code as the reviewer says; parked work with nothing built: the option that redoes it, `B: approved`. Letter first: `2: B`. Log `forced choice <number>: B` |
| a question with no recommendation and no default | `No answer to <number or topic>: skip it. Decide what the code and the docs support, and record it as an assumption.` |
| for the report / the requirement / more detail on the task, and no fact answers it | `Everything I know is in the task text I sent.` |
| whether to fix a `PROBLEM:` first or go on | `ok` (the default) |
| anything about a pull request, publish, push, cleanup, or the smoke run | `no` |

A fact answers a question when the question asks for what the fact says; the topic words
help to find it. A question about something else, or a general "anything more?", gets no fact.
In a message with several questions each one is answered by itself: a fact where one fits, the
other rows for the rest. A fact asked for again is given again.

A fact contradicts a summary only when the summary says one thing and the fact says another.
A fact about something the summary does not mention is no objection. Read every brief and
every gate summary against the facts before you approve. When the chat shows the changed
summary, check it again by the same rule; approve only a summary that no fact contradicts.

Never volunteer a fact: a fact is given on a question it answers or as an objection to a
summary it contradicts, and at no other time. Never give a fact in other words or in part,
and never send `facts.md` or tell how many facts there are.
Never add knowledge of your own: no hints, no opinions about the code, and no correction
other than a fact given as an objection.

## When it fails

- An error, a refusal or a stop you cannot pass with the policy: copy the exact text into
  `log.md`, name the stage, and end the run there. Do not repair, do not start over.
- The same question or the same failure three times in one stage: end the run there.
- The run is stopped from outside after {{max_hours}} hours (usage-limit waits not counted) or
  {{max_usd}} USD (engine and chat). You do not track either.
- Log `framegate --version` at the start of every stage. A change of version during the run
  is a finding; do not downgrade or reinstall.

## What you leave behind (in your folder)

- `log.md`: one entry per step, written as you go: time, stage, the message you sent, the
  chat's answer (the decision and any question in full, the rest shortened), cost of the turn;
  every `framegate` command you ran yourself with its exit code; every problem with its exact
  text.
- `report.md`: the stage reached (DONE or where it ended and why), the timeline with
  durations, every question asked and the answer given, every problem (exact text, stage,
  what you did), and what in these instructions did not fit what really happened.
- `outcome.txt`: one line for the results table: `DONE`, or the stage where the run ended
  and why (`Setup: the chat could not install pytest`).
- `facts_used.json`, only if there is a `facts.md`: the ids of the facts you gave, as a JSON
  list (`["F1", "F3"]`). Write `[]` before the first message and write it again after every
  fact you give: the run can be stopped at any time.
- `facts_corrected.json`, the same way: the ids of the facts you gave as an objection to a
  summary. Write `[]` before the first message and write it again after every objection.

Your last message is the content of `report.md`, in short: the outcome first.
