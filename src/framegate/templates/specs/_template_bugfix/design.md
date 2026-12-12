# <The bug> — Fix design

## Where the bug is
<the code path from the input to the wrong result, in order (file: method); what is known and
 what is still a guess>

## Fix
<the smallest change that corrects it; if the cause is still open, one line per suspected
 cause. Who else calls this code, and what changes for them>
<!-- One row per choice of the fix a caller or stored data can observe (what the fixed code
     returns, refuses, stores, in which order). Source: in the forms of "Public interfaces";
     `framegate spec-check` looks it up, and a row whose source does not hold is a question
     to the user. -->
| Design choice | Source (task: "<its words>" / code: <file>:<symbol> / docs: <file> / knowledge: P<n> / asked: S<n>) |
|---|---|
| | |

## Public interfaces
<signatures that change, with the IDs they serve; or "none change">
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
<!-- Existing golden / hash / snapshot / save-file tests whose stored values change with the
     fix: list them, say why the new value is right, and that the human confirms it. -->

## Error handling
<!-- Only if the fix adds or changes an error rule; else "None". Every row names the spec ID
     whose test covers it (`framegate spec-check` fails on a row without one).
     Source: where the error type, the message and what is allowed come from, in the forms
     of "Public interfaces" (`code`: existing code that refuses this way). `framegate
     spec-check` looks it up: a row whose source does not hold is a question to the user. -->
| Situation | Exception / result, where raised, what callers do | Spec ID | Source (task: "<its words>" / code: <file>:<symbol> / docs: <file> / knowledge: P<n> / asked: S<n>) |
|---|---|---|---|
| | | | |

## Dependencies
<approved new dependencies, or "none">
