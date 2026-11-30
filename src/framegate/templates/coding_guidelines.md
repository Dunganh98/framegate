# Coding guidelines

- Before you write code, take the first of these that does the job: no code (nothing in the
  spec needs it); code this code base already has; the standard library; an installed
  dependency; one clear line; the least code that does it.
- The smallest diff that meets the spec.
- No speculative options, helpers or abstractions: nothing the spec does not need today.
- Comments: at most 2 lines, and only for what the code cannot say.
- Never change behaviour to satisfy a tool (lint, formatter, coverage): restore the original
  line instead.
- Match the style of the surrounding code.
