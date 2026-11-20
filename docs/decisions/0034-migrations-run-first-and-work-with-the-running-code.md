# 0034. Migrations run before the new code starts, and work with the code already running

- Status: accepted
- Date: 2026-11-19

## Context

Kamal replaces containers without downtime: the old containers keep serving until the new ones pass their health check. A migration that runs before the new code starts therefore runs while the old code is still live. `teimerr migrate` runs Alembic's `upgrade head`, which fails when the database is at a revision the image doesn't know. That is the case when Kamal rolls back to an older image, or when a self-hoster pins an older tag. Migrating at every web start was the alternative: no hooks, but every restart migrates, and Compose already has a separate one-shot step.

## Decision

- **Kamal:** a `pre-deploy` hook runs `kamal app exec --primary --version "$KAMAL_VERSION" "teimerr migrate"`, only when `KAMAL_COMMAND` is `deploy`. A failed migration stops the deploy before any new container boots.
- **Compose:** a one-shot `migrate` service, which `web` and `worker` wait for (`depends_on: service_completed_successfully`).
- **Every migration works with the previous release's code.** A change the old code can't live with is split across releases: add the new column or table first, and remove the old one in a later release, once no running code uses it.
- A Kamal rollback skips the migration and is safe only across migrations that follow that rule. Going back to an older release is not supported in Compose: `migrate` stops, `web` doesn't start, and the way back is restoring a backup.

## Consequences

- Renames and drops take two releases.
- The rule is in CLAUDE.md, without a check yet. A later check could run the previous release's tests against the new schema.
- Reported elsewhere, and to be checked on the first `kamal setup`: on a fresh host, `kamal app exec` in the hook can fail because the env file isn't on the host until a container has booted.
