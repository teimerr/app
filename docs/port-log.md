# Port log

One row per feature ported from 007, the single-user app Teimerr rebuilds. 007 paths are relative to `backend/app/` in the 007 repository. Update the row in the pull request that ports the feature.

Status is one of: not started, in progress, done.

| Feature | Phase | 007 source | Status | What changed |
| --- | --- | --- | --- | --- |
| Live updates | 0.5 | `events/bus.py`, `api/events.py` | done | Postgres NOTIFY on commit and one LISTEN connection per web process, instead of in-process queues; one stream per device session, closed when the session ends; `ready` and `heartbeat` events; IDs only. |
| Background loops | 0.5 | `cron.py` | done | Procrastinate jobs in a worker process instead of asyncio loops in the web process; periodic per-user work through the fan-out, with per-user locks and coalescing. No pause switch (`state.auto_poll_enabled`). The loops themselves are ported with their features in Phases 1 and 2. |
| Live updates in the app | 0.7 | `frontend/src/lib/events.ts` (outside `backend/app/`) | done | Streaming fetch with a bearer token on every platform, instead of the browser's `EventSource`; events carry IDs and the app refetches, instead of carrying whole tasks; reconnects with backoff and refetches on `ready`. |
| Push transport | 0.6 | `services/notifications/push.py`, `services/notifications/ntfy.py` | done | Expo, to each device a user registered, instead of Home Assistant or ntfy to one phone. A user job with retries instead of fire-and-forget in the caller; tokens Expo reports as gone are deleted. Titles and bodies are never logged (007 logged titles). |
| Container image and deployment | 0.8 | `Dockerfile`, `docker-entrypoint.sh`, `docker-compose.yml`, `Caddyfile`, `.github/workflows/ghcr.yml` (outside `backend/app/`) | done | Migrations run once before an upgrade starts (a Compose service, a Kamal hook), not in the entrypoint at every start; `web`, `worker` and `migrate` are commands of one image; amd64 and arm64; images tagged `edge`, `sha-<7>` and per release instead of `latest`; Postgres has no host port; no webclicker. |
| Task close, dismiss, reopen | 1.1 | `services/task/close.py` | not started | Status lives on the task, not on its latest input; closed tasks are kept instead of deleted. |
| Recurrence | 1.1 | `services/task/recur.py`, `tests/test_recurrence.py` | not started | Repeat rules stored as RRULE strings (python-dateutil). |
| Correction feedback | 1.1 | `task_overrides` | not started | Becomes `task_feedback`, written whenever a user changes a field the agent set. |
| Manual extraction | 1.3 | `agent/prompts/manual.py`, `agent/manual/runner.py` | not started | Pydantic AI with a typed result; no notes, calendar or hand-off parts; Jev asked separately. |
| Due date normalization | 1.3 | `normalize_agent_due_date` and its tests | not started | |
| Jev trial | 1.5 | `agent/triage/`, `docs/jev-plan.md` | not started | Judgments only, code decides; answers stored on the run, not on the task. |
| Calendar labels | 2.2 | `services/calendar/labels.py`, `services/calendar/client.py` | not started | The app owns the labels and writes them to its own calendar; 007 only read them. |
| Calendar sync | 2.3 | `services/calendar/discover.py` | not started | Per-user jobs with polling instead of in-process loops. |
| Calendar writes | 2.4 | `services/calendar/events.py`, `_apply` in `services/plan/replan.py` | not started | All writes go to the app's own calendar, with event IDs derived from the task. |
| Planner | 2.5 | `services/plan/solver.py`, `services/plan/features.py` | not started | No commute routing; preferred hours from each user's working hours. |
| Missed-slot replan | 2.5 | `_replan_missed` in `services/plan/cue.py` | not started | Per-user jobs with `coalesce` and `per_user_lock` instead of module globals. |
| Notifications: ledger, tags, actions, clearing | 4 | `services/notifications/notify.py`, `messages.py`, `reconcile.py`, `settle.py`, `db/models/notification.py` | not started | |
