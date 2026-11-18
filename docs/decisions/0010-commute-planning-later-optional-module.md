# 0010. Commute planning returns later as an optional module

- Status: accepted
- Date: 2026-11-18

## Context

Phase 2 (Google Calendar and the planner) ports 007's planner, `services/plan/solver.py`, which places tasks into the calendar with CP-SAT (OR-Tools). 007's solver also plans commutes: a routing part built from `AddCircuit`, bike state and travel legs.

## Decision

The Phase 2 port leaves commute planning out. The solver comes over as a pure module without the routing part. Commute planning returns later as an optional module.

## Consequences

- Leaving out the routing is a large simplification of the solver port.
- When commute planning returns, it adds travel legs to the solver again.
- Like the other optional modules, it will be off by default, switched on per user, and listed in the feature list of `GET /api/server-info`. Optional modules come after Phase 4; their order is open.
