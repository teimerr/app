# 0007. No import of 007 data

- Status: accepted
- Date: 2026-11-18

## Context

007, the earlier single-user app that Teimerr rebuilds, has its own history of inputs, tasks and corrections. Teimerr will later have learners (slot preferences, duration correction, capacity; planned for Phase 6) that train on this kind of history. The question was whether to import 007's data into Teimerr.

## Decision

No 007 data is imported. Teimerr starts with empty history.

## Consequences

- The learners train only on what Teimerr collects from Phase 1 on, so the data they need is recorded from the start:
  - closed tasks stay in the database, because the learners and the follow-through metric need them (in 007, closing a task with no input deleted it);
  - an update to a field the agent set writes a `task_feedback` row;
  - `schedule_log` fills from the first day of Phase 2.
- 007 remains the behaviour reference for the code, not a data source. Its inputs are read locally only to model synthetic eval fixtures, and their content stays out of the repo (0008).
