# <Feature name> — Design

## Modules and responsibilities

## Public interfaces
<signatures exactly as in the stubs; every function lists the IDs it serves>
<!-- One row per NEW or CHANGED public member: its name, signature, parameter types, default
     values, error type / message, stored or wire format. Shape from: `task: "<the task's
     words, copied>"`, `code: <file>:<symbol>` (the existing code it follows), `docs: <file>`,
     `knowledge: P<n>` or `asked: S<n>` (a recorded answer). `framegate spec-check` looks
     each one up: a row whose source does not hold is a question to the user. It fails a
     public name of the stubs without a row. -->
| New / changed member | Shape from (task: "<its words>" / code: <file>:<symbol> / docs: <file> / knowledge: P<n> / asked: S<n>) |
|---|---|
| | |

## Input domain and copy semantics
<!-- One row per public method / type above. Outside the domain: what happens (raise, clamp,
     undefined and untested). Copy: what a copy / clone / returned collection shares. -->
| Member | Parameter | Valid domain | Outside the domain (NaN, ±Inf, null, undefined enum, ...) | Copy: deep / shallow / shared |
|---|---|---|---|---|
| | | | | |

## Mirrored code
<!-- Only when a requirement says "as <X> does / computes". One row per such requirement: the
     method and lines of X, and every choice X makes that the new code (and the tests' data)
     must copy: cut-offs, raw vs clamped values, tie-breaks, order of checks. A port ("Ported
     from" in requirements.md) needs no rows here. -->
| Requirement | Mirrors (file: method, lines) | Choices to copy / fields that change |
|---|---|---|
| | | |

## Data flow
<!-- Existing golden / hash / snapshot / fingerprint / save-file tests that serialize a type this
     feature changes: list them, and say for each new member whether it is in or out (and how the
     test leaves it out). -->

## Error handling
<!-- One row per rule. Every row names the spec ID whose acceptance criterion tests it: a rule
     written only here gets no test (`framegate spec-check` fails on a row without an ID).
     Source: where the error type, the message and what is allowed come from, in the forms
     of "Public interfaces" (`code`: existing code that refuses this way). `framegate
     spec-check` looks it up: a row whose source does not hold is a question to the user. -->
| Situation | Exception / result, where raised, what callers do | Spec ID | Source (task: "<its words>" / code: <file>:<symbol> / docs: <file> / knowledge: P<n> / asked: S<n>) |
|---|---|---|---|
| | | | |

## Command-line surface
<!-- Only for a feature with a command or script (else "None"): one row per option. Source:
     as in "Error handling". -->
| Option | Default | Given without a value | Bad value: message + exit code | Spec ID | Source (task: "<its words>" / code: <file>:<symbol> / docs: <file> / knowledge: P<n> / asked: S<n>) |
|---|---|---|---|---|---|
| | | | | | |

## Dependencies
<approved new dependencies, or "none">

## Architecture constraints
<import/layer rules; mirror them in the import checker config>
