# CLAUDE.md

Teimerr is a multi-user, open-source task agent: an Expo app (iOS, Android, web) and a self-hostable Python server. It rebuilds the single-user app 007 one feature at a time. Decisions are in [docs/decisions/](docs/decisions/), porting status in [docs/port-log.md](docs/port-log.md).

## Fixing mistakes

- Always fix the root cause, even when that means a bigger rework, instead of a quick and dirty hotfix. Then set up a lint rule (or a type, test or API change) so the same mistake fails CI in the future, and fix every existing instance it finds.
- Prefer, in this order: a design that makes the mistake impossible, a type, a lint rule or architecture test, and only then a line in this file. A comment explaining a bad pattern doesn't stop the next instance; an error does.
- Where rules go. Each rule's message says what to do instead.
  - Python imports and calls: `[tool.ruff.lint.flake8-tidy-imports.banned-api]` in [pyproject.toml](pyproject.toml).
  - Anything structural in Python (layering, schema conventions): a test under `apps/server/tests/`.
  - TypeScript: the project rule lists at the top of [eslint.config.js](eslint.config.js) (`projectSyntaxRules`, `phoneGlobals`, …). ESLint lints every tracked JS/TS file; `pnpm lint` fails if a file is skipped.
- Name the new check in the PR description ("Checks added" in the template).

Background: Lauren Tan, "All Code Is Slop (Except Mine)", AI Engineer CODE 2026.

## Commands

Run all of these before calling a task done; CI runs the same ones.

```sh
docker compose up -d --wait db     # Postgres 18 + pgvector for the tests
uv sync && pnpm install
uv run ruff format . && uv run ruff check . && uv run pyright && uv run pytest
pnpm lint && pnpm typecheck && pnpm test
pnpm e2e:coverage && pnpm e2e      # Playwright: the exported web build against a real server
pnpm api:generate                  # after any API change; commit the result
pnpm theme:sync                    # after changing packages/core/src/theme.json
docker build -t ghcr.io/teimerr/teimerr:dev . && scripts/compose-smoke-test.sh dev   # after changing the Dockerfile or deploy/compose
```

Run the server with `export DATABASE_URL=postgresql://teimerr:teimerr@localhost:5432/teimerr` and `export SECRET_KEY=$(openssl rand -base64 32)`, then `uv run teimerr migrate`, `LOG_FORMAT=console uv run teimerr web` and, for background jobs, `LOG_FORMAT=console uv run teimerr worker`. With `WEB_APP_DIR=apps/app/dist` (after `pnpm --filter @teimerr/app web:export`) it serves the web app too; the log prints a setup code for its `/setup` screen. [docs/configuration.md](docs/configuration.md) lists every setting. Tests make a database of their own for each run, and so does the e2e server (`apps/server/tests/e2e_server.py`), which Playwright starts.

## Layout

| Path | What |
| --- | --- |
| `apps/server/` | Python: FastAPI web + worker (uv). Package `teimerr` in `src/`: `db/`, `jobs.py`, `services/`, `web/`, `worker.py`, `observability/`; `tests/` mirrors it. |
| `apps/app/` | Expo app. Screens in `src/app/` (Expo Router); components in `src/components/`, those from React Native Reusables in `src/components/ui/` (ours to edit, decision 0028); sessions, data and live updates in `src/lib/`; Playwright specs in `e2e/`. |
| `packages/core/` | Pure TypeScript shared by the app: time, formatting, server address. |
| `packages/api-client/` | Generated from the server's OpenAPI spec. Never edit by hand. |
| `Dockerfile` | The one server image, web app included (decision 0031). |
| `deploy/compose/` | Self-host Docker Compose with Caddy; its README is the self-hosting guide. |
| `evals/` | Eval runner and synthetic fixtures. |

Inside `teimerr`, each part imports only the parts below it: `settings`, then `observability` and `db`, then `jobs`, then `services`, then `web` and `worker`, then `cli`. Only `web` imports FastAPI or Starlette, so the logic that the API and the jobs share stays free of HTTP. Only `web.oauth` imports authlib (decision 0019), and only `jobs` imports Procrastinate (decision 0023). A new top-level package needs an entry in `MAY_IMPORT` first (decision 0018). [test_layering] Helpers that tests import live in `tests/support.py`, and fixtures live in `conftest.py`.

## Multi-user rules

The checks named in brackets enforce a rule today. Rules without one get a check when the code they govern arrives.

- Every table with user data has `user_id … references users on delete cascade`, an index starting with `user_id`, and forced row-level security with a policy for `teimerr_app` and one for `teimerr_system`. A foreign key between two users' tables includes `user_id`, so a row can't point at another user's row. [test_schema]
- Every new table with `user_id` gets a factory in `ROW_FACTORIES` (`apps/server/tests/factories.py`), and its `teimerr_app` grants go into `APP_PRIVILEGES` with the reason. Narrow a policy with `AS RESTRICTIVE`, never a second permissive one. [test_tenancy: cross-user tests; test_schema]
- Every request and job uses `Database.user_session(user_id)`, which runs each transaction as `teimerr_app` with `app.user_id` set. `Database.system_session()` sees every user's rows and is only for cross-user work: fan-out jobs, housekeeping, login lookup, invite redemption, push token registration (decision 0025). Nothing else switches roles or sets `app.user_id`; a connection opened any other way sees no rows. The job queue's own connections are `teimerr_queue`, which reaches nothing in `public`. [test_db_scoping, test_job_queue]
- No per-user state in module globals or process memory. Use the database, `per_user_lock` and `coalesce`. 007 kept replan state in module globals, which only works for one user in one process.
- Background work is a job (`teimerr.jobs`, decision 0023). A user job (`@user_job`) does one user's work through its `UserScope`; define it next to the service it calls and queue it with `job.defer(db, user_id)` in the transaction of the change that calls for it. A job's `args` are IDs only, because Procrastinate logs them. A job that calls an outside service uses `UserScope.http`, which tests replace with a fake (`support.FakeExpo`). Periodic per-user work is a `PeriodicKind` in `teimerr.worker.PERIODIC_KINDS`, with a query for the users due, decided from their own state. Cross-user jobs (`@system_job`) are only the fan-out and housekeeping, all in `teimerr.worker`. [test_worker; test_layering: only `jobs` imports Procrastinate; `defer` refuses another user's job in a user's session]
- A service that changes what a user's apps show calls `live_updates.notify_user(db, user_id, resource, id)` in the same transaction; the apps refetch on the event. Events carry IDs only.
- Environment settings describe the instance only and live in `teimerr.settings.Settings`, documented in [docs/configuration.md](docs/configuration.md). Per-user preferences and login providers live in the database (decision 0015). [test: every setting documented]
- Async all the way: no sync SQLAlchemy sessions or engines, no blocking calls in async code. [ruff TID251, ASYNC] Async connections come from `teimerr.db.database` (`create_db_engine`, `owner_engine`, `connect_listener`, `queue_pool_settings`), whose `AsyncConnection` closes a connection attempt that is cancelled; psycopg's own leaves it open for a minute. [ruff TID251: `psycopg.AsyncConnection`, `create_async_engine`; test_database]
- Postgres: JSONB never JSON, `timestamptz`, text never `varchar`, state columns are text with a CHECK constraint, keys from `uuidv7()`. [test_schema; ruff TID251 for `JSON` and `Enum`]
- Rows come back whole from a write: models keep `Base`'s `eager_defaults`, and nullable columns are declared with `_nullable()`. Sessions close with their block, so a value left to load later can't be read. ORM attributes take Python values, never SQL expressions (`expires_at=datetime.now(UTC) + …`, not `func.now() + …`); use `update().values()` for SQL-side values. [test_models; the session refuses to flush a SQL expression]
- Migrations are hand-written SQL in `apps/server/src/teimerr/db/migrations/versions/`; start one with `uv run alembic -c apps/server/alembic.ini revision --rev-id 0002 -m "…"`. A table's row-level security and grants go into the migration that creates it. Change `teimerr.db.models` with it. [test_migrations: models match, every revision downgrades]
- A migration works with the previous release's code, which keeps serving while it runs (decision 0034). Split a change the old code can't live with across releases: add the new column or table first, remove the old one in a later release.
- Routers stay thin. Logic lives in services that the API and the jobs both call.
- App-facing endpoints live under `/api/v1`. Outside it are only `GET /api/server-info`, which tells an app what a server supports, the health checks `/healthz` and `/readyz`, which deployments depend on, and, left out of the OpenAPI spec, the OAuth endpoints under `/oauth/` (decision 0019). The API only grows: old apps meet new servers and new apps meet old self-hosted servers. [test_api_contract, including the list of routes outside the spec; CI: oasdiff breaking-change check, generated client up to date]
- Every error response of the API is Problem Details (RFC 9457), sent as `application/problem+json`. Raise `teimerr.web.errors.ApiError`, never `HTTPException`. The OAuth endpoints answer with OAuth errors (RFC 6749 §5.2), redirected to the app where they can be. [ruff TID251; test_api_contract checks every operation documents its errors as `Problem`]
- An API route that needs the caller takes `CallerDep` (or `AdminDep`) from `teimerr.web.auth`: a valid access token whose device session is still active. Login, setup and invite routes take `rate_limited(limit, answer=…)`, counted per client address in Postgres; `answer` makes the 429 an OAuth error or an HTML page to match the route.
- Screens belong to the app, never the server. The server renders one page, the sign-in error page, for errors it can't send back to the app (decision 0022). [test_api_contract: the routes outside the spec]
- Font and colors come from `packages/core/src/theme.json`, for the app and for the server's error page alike. App code styles with classes naming theme colors (`bg-background`, `text-muted-foreground`), or takes values from `@teimerr/core`'s theme, and sets no color or font of its own; Tailwind's own palette isn't configured [ESLint: color literals and palette classes]. The web app renders them [e2e: theme.spec.ts]; `src/global.css` is generated from the theme [vitest: theme-css.test.mts]; the server ships an equal copy and its templates set no color or font [test_theme]. After changing the theme, run `pnpm theme:sync`.
- The app talks to whichever server the user chose. No hard-coded Teimerr hostnames [ESLint]; features come from `GET /api/server-info`.
- Code that ships to phones (`apps/app/src`, `packages/*/src`) can't assume web or Node globals behave the same on React Native. [ESLint: no global `URL`] Browser APIs are used only in `.web.ts` files next to the phone version (`browser`, `token-store`, `push`, `share`), so phone code never touches one. [ESLint: no `window`, `navigator`, `localStorage`… outside `.web.ts`]
- The app's server data goes through TanStack Query, cached on the device and written there within the tap that changes it. The cache holds only what the server said; changes on their way are drawn over it from the mutation queue (`useTaskList`), so no refetch hides one. A change that must survive being offline is a mutation with defaults registered when the session starts (`registerTaskMutations`), so it resumes after a restart, in order. Its request must be safe to repeat: a create sends an ID the app chose. Its callbacks start refetches without waiting for them: TanStack resumes paused changes before paused queries, so a change that waits for a refetch the network cut off holds the changes behind it forever. [vitest: tasks.test.ts] A server out of reach counts as offline (`serverUnreachable`): changes wait, they don't fail.
- Tokens: phones keep the refresh token in secure storage, the web app never sees it (httpOnly cookie). Access tokens live in memory. Only the server's `invalid_grant` means the session ended; then the app signs out and clears its cache. Anything else in the way of `/oauth/token` (a captive portal, a proxy) is a try-again-later.

## Logs and error reports

- Log with `structlog.stdlib.get_logger(__name__)` and key-value pairs: `log.info("task_created", task_id=task.id)`. Every line carries `request_id` during a request.
- Logs and exception messages hold IDs, not content: no task titles, email text, tokens or query strings. Secrets that travel in URLs (invite and setup codes) go in the query string, which the access log leaves out, never in the path. The one secret logged on purpose is the first-start setup code (decision 0015). Logs and error reports replace the messages of libraries that quote rows or input (`teimerr.observability.redaction`), and error reports drop request data and local variables [test_request_context, test_error_tracking]. The messages of our own exceptions are kept, so they must not contain content either.

## Tests

- Every PR has tests. Python tests run against a real Postgres; don't mock it away and don't skip when it's down.
- Every screen needs a Playwright test. `pnpm e2e:coverage` fails when a screen in `apps/app/src/app/` isn't visited by any spec's `page.goto()`. Specs import `test` from `e2e/fixtures.ts`, which fails a test on browser console errors; a test that provokes an error response names it in `allowedBrowserErrors`.
- E2E tests run against a real server with a fake Google (`apps/server/tests/e2e_server.py`). Each test signs up people of its own (`e2e/helpers.ts`) and is a client address of its own, so tests run in parallel without sharing state.
- Flaky tests get fixed, not retried or skipped: CI fails a run in which a test only passed on retry.

## 007 reference

- `../007` is the behaviour reference. Claude Code reads it when it is listed under `permissions.additionalDirectories` in `.claude/settings.json`. Paths like `services/plan/solver.py` are under `backend/app/` there.
- Read it to understand what a feature does and why. Don't copy its single-user assumptions: one process, in-memory queue and event bus, module-level state, sync database sessions inside async code.
- A PR that ports a feature names the 007 files and what changed, and adds a row to [docs/port-log.md](docs/port-log.md).

## Working rules

- Before coding a PR, write a short design note with the tradeoffs and a recommendation, and get it approved.
- One decision, one file in `docs/decisions/`.
- Expo changes every SDK. Read the docs for the SDK in `apps/app/package.json` (<https://docs.expo.dev/llms.txt>) rather than relying on memory, and add Expo packages with `pnpm --filter @teimerr/app exec expo install <package>`.

## Buttons

- In horizontal action groups, place Cancel on the left and the primary action, such as Continue, on the right. Keep the rendered and keyboard tab orders aligned. Pressing Enter in a form field should still submit the primary action.
- Use the ghost style for Cancel when it sits beside a primary action. Reserve outlined buttons for standalone actions that need a visible boundary. Keep the keyboard focus ring on both.
- Use the shared Button for app actions, including branded ones. Make hover, press, focus, and disabled states visible in light and dark themes. Bundle artwork for first-render controls so it can appear with the control.
- Loading never changes the size or place of anything, so nothing moves under the pointer. A Button takes `loading` (the spinner's label), which covers its label with a centered spinner at the same size [ESLint: no Spinner inside a Button]. A screen waits for all its data and appears once, as the account screen does.
