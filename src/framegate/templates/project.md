# Project knowledge

<!-- Read by the spec dialogue and by every agent (test writer, test reviewer, implementer,
     reviewer, diagnosis, retro). Facts about this project that no single spec repeats: one line
     each, short, verifiable. Keep it under ~150 lines: merge or delete lines that no longer hold.
     The retro proposes additions ("## Project knowledge" in retro_proposals.md);
     `framegate learn <feature> <K-numbers>` keeps the ones you accept as records in
     knowledge.jsonl beside this file (the agents get them too). Agents cannot edit either
     file during a run. -->

## Architecture rules
<!-- layers, what may import what, where new code goes -->

## Never changes
<!-- hashes, save / wire formats, public APIs, golden files; and how tests exclude new members -->

## Test harness
<!-- fast vs slow tests (filters), how fixtures are made (seeds, factories, recordings), how to
     find data for a situation (scan commands) -->

## Tools
<!-- project commands agents may use (they also need a [phases.<P>] tools rule) -->

## Off-limits
<!-- files, folders or practices agents must not touch. Not needed here: dot folders of
     tools (.serena/, .vscode/, .venv/, ...) are machine files, not project context;
     framegate ignores them and no agent may write them ([git] machine_files) -->
