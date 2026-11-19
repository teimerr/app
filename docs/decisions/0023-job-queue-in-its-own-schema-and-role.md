# 0023. The job queue gets its own schema and role; jobs are user jobs or system jobs

- Status: accepted
- Date: 2026-11-18

## Context

The plan runs background work on Procrastinate, a job queue stored in Postgres, so a job can be queued in the transaction of the change that calls for it. Procrastinate brings its own tables, functions and enum types, named without a schema, with `bigserial` keys and no row-level security. `public` follows Teimerr's conventions (uuidv7 keys, no enums, forced row-level security), and tests check them there. Procrastinate's own work (fetching jobs, heartbeats) needs to read every job, which holds IDs of every user. Plan 0.5 also asks for two kinds of job: user jobs scoped to one user, and a short list of cross-user system jobs.

## Decision

- **A `procrastinate` schema.** Migration 0003 runs Procrastinate 3.11.0's `schema.sql`, kept next to the migrations, with the search path set to that schema. Runtime connections search `public, procrastinate`. A test compares the schema the migrations build with the installed Procrastinate's `schema.sql`, so a version bump fails CI until a migration applies Procrastinate's own migration files.
- **A `teimerr_queue` role** for Procrastinate's pool and its LISTEN connection. It has full rights in `procrastinate`, including on tables later migrations add there (default privileges), and none in `public`. `teimerr_app` and `teimerr_system` may only add jobs: `INSERT`, and `SELECT` on the ID and the queueing lock, which Postgres needs to name a duplicate lock.
- **User jobs** (`@user_job`) take a user ID and get a `UserScope`, whose sessions see only that user's rows. A user's session can queue jobs only for that user. **System jobs** (`@system_job`) are periodic and all live in `teimerr.worker`: the fan-out, housekeeping, and the retry of jobs whose worker died. A queueing lock keeps runs from piling up; they take no lock, because a run whose worker died would hold it, and the retry job couldn't then put its own stalled run back. So each copes with an overlapping run of itself. Only `teimerr.jobs` imports Procrastinate.
- **Per-user locks** belong to the job (`per_user_lock`); **coalescing** is chosen when queueing and uses a savepoint, so a duplicate doesn't abort the caller's transaction.
- **Successful jobs are deleted when they finish**; failed ones are kept 7 days.

## Consequences

- One more role on the Postgres server. A login that didn't create it needs a superuser's `GRANT`, as for the other two.
- Every Procrastinate upgrade that changes its schema needs a hand-written migration. Procrastinate splits its migrations into ones to run before and after deploying; ours run before.
- A coalesced defer costs a savepoint. The fan-out queues each user's job in its own transaction, so it never piles up thousands of savepoints in one.
- A stalled job is put back within a minute, since it would hold its per-user lock forever.
