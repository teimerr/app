# 0011. Other 007 features: later modules, a Jev trial, or dropped

- Status: accepted
- Date: 2026-11-18

## Context

Besides capture and planning, 007 has points for completed tasks, sleep data, the Jev classifier (TypeSafe), Home Assistant, a TUM room lookup, kotx and webclicker. Jev gives cheap typed judgments with calibrated probabilities. 007 parked it in October 2026: measured on 007's history, only dropping obvious non-tasks from Gmail and Slack held up, while labels, estimates and matching were worse than the agent.

## Decision

- Points for completed tasks and sleep data return later as optional modules.
- Jev gets a measured trial in Phase 1 and a test on Gmail in Phase 3.
- Home Assistant, the TUM room lookup, kotx and webclicker are dropped.

## Consequences

- Optional modules are off by default, switched on per user, and listed in the feature list of `GET /api/server-info`.
- Jev is off by default. `JEV_MODE` (off / shadow / on) is instance-wide. In shadow mode the extraction job stores Jev's answers with the agent's run while the agent still decides. The eval runner scores Jev next to the agent and the trivial baseline, and each field ends with a decision note: act on it above a threshold, keep it in shadow, or drop it.
- Phase 3 repeats the not-task drop test on Gmail, where 007 found Jev useful.
- Jev is a US-processed API. The hosted privacy policy names TypeSafe before hosted turns it on, and its data retention terms get rechecked first.
- 007's kotx and Jev columns on tasks are not carried over.
