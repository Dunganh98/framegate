# <The refactor> — Target design

## Modules and responsibilities
<the structure after the refactor: per file / type one line on what it is for, and where each
 piece of today's code goes>

## Public interfaces
<the signatures callers and tests use: unchanged, or moved / renamed (old -> new); a renamed
 public member needs every caller listed>
<!-- One row per NEW or CHANGED public member: its name, signature, parameter types, default
     values, error type / message, stored or wire format. Shape from: `task: "<the task's
     words, copied>"`, `code: <file>:<symbol>` (the existing code it follows), `docs: <file>`,
     `knowledge: P<n>` or `asked: S<n>` (a recorded answer). `framegate spec-check` looks
     each one up: a row whose source does not hold is a question to the user. It fails a
     public name of the stubs without a row. -->
| New / changed member | Shape from (task: "<its words>" / code: <file>:<symbol> / docs: <file> / knowledge: P<n> / asked: S<n>) |
|---|---|
| | |

## Data flow
<!-- Existing golden / hash / snapshot / save-file tests that touch the code in scope: they
     must stay byte-identical. List them. -->

## Error handling
<!-- Only if the refactor adds or changes an error rule; else "None". Every row names the spec
     ID whose test covers it (`framegate spec-check` fails on a row without one).
     Source: where the error type, the message and what is allowed come from, in the forms
     of "Public interfaces" (`code`: existing code that refuses this way). `framegate
     spec-check` looks it up: a row whose source does not hold is a question to the user. -->
| Situation | Exception / result, where raised, what callers do | Spec ID | Source (task: "<its words>" / code: <file>:<symbol> / docs: <file> / knowledge: P<n> / asked: S<n>) |
|---|---|---|---|
| | | | |

## Dependencies
<approved new dependencies, or "none">

## Architecture constraints
<import/layer rules the new structure must keep>
