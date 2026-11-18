# 0018. Server packages by layer, with a test for the imports

- Status: accepted
- Date: 2026-11-18

## Context

After 0.2 and 0.3, the `teimerr` package held 17 modules side by side: database access, HTTP plumbing and logging setup, with only the route handlers in a subpackage. Login (0.4), the worker and live events (0.5) and push (0.6) each add several modules, and the flat layout said neither where they go nor what they may depend on. The tests were flat too.

## Decision

The package is split by what code talks to:

- `db/`: the engine, roles and scoped sessions (`database.py`), the models and the migrations.
- `web/`: the FastAPI app (factory, problem responses, middleware, dependencies, OpenAPI spec), with route handlers in `web/routes/`.
- `observability/`: logs, error tracking and redaction, which every command sets up.
- `cli.py`, `settings.py` and the version stay at the top.

Each part imports only the parts below it: `settings`, then `observability` and `db`, then `web`, then `cli`. Only `web` imports FastAPI or Starlette. `test_layering` checks both, and fails for a new top-level package until it is given a place. The logic that the API and the jobs share is expected to go into `services/`, which may import `db`, `observability` and `settings`. The worker (0.5) is expected to go into `worker/`, which may also import `services`.

Tests mirror the parts (`tests/db/`, `tests/web/`, `tests/observability/`), and tests that cover the whole server stay at the top. Helpers that tests import live in `tests/support.py`, and fixtures live in `conftest.py`. pytest runs in importlib mode, so two folders can hold test files of the same name.

## Consequences

- Services can't raise `ApiError`, because it lives in `web`. The first service that needs to fail a request raises its own exception, and `web` maps it to a problem. That shape gets decided with the first such service.
- Logger names moved with their modules: `teimerr.request_context` is now `teimerr.web.request_context`. Nothing had been deployed that reads them.
