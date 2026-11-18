# 0014. Corrections become checks, not prose

- Status: accepted
- Date: 2026-11-18

## Context

Much of Teimerr's code will be written with coding agents. When an agent repeats a mistake, the easy response is another line in CLAUDE.md or a code comment. Prose is advisory, though: it gets missed, goes stale, and doesn't stop the next instance. Lauren Tan's talk "All Code Is Slop (Except Mine)" (AI Engineer CODE 2026) argues that a correction should land in the codebase as something executable.

## Decision

- A bug is fixed at its root cause, even when that takes a bigger rework than a hotfix.
- Each fix comes with a check that fails on the same mistake: preferably a design or type that makes it impossible, otherwise a lint rule or test. Existing instances are cleaned up in the same change.
- Python rules go in ruff's `banned-api` table or a structural test; TypeScript rules go in the project section of `eslint.config.js`. Each rule's message says what to do instead.
- CLAUDE.md states this rule and lists only what can't be checked yet.

## Consequences

- Fixes take longer, and review asks "which check stops this from coming back?"
- Lint configuration grows with the project's history. Each rule's message carries its reason, so the rules stay understandable without a separate document.
- Examples from the first PR: the global `URL` is banned in code that ships to phones, because React Native's `URL` doesn't validate or normalize like the standard one; `httpx` is banned in favour of `httpx2`, which Starlette's test client now expects.
