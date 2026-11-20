# 0035. Staging runs Postgres on its own server; managed Postgres is chosen before Cloud opens

- Status: accepted
- Date: 2026-11-19

## Context

The plan asked 0.8 to compare two or three managed EU Postgres providers for staging. Hetzner has no managed Postgres of its own; others run one in its datacenters (Ubicloud, in Germany). Decision 0017 already made the schema work on managed Postgres: one login with `CREATEROLE`, no `BYPASSRLS`. What a provider must offer is known: Postgres 18 (for `uuidv7()`), pgvector, a direct connection that isn't pooled (for `LISTEN`), a login with `CREATEROLE`, and an EU region.

## Decision

- Staging runs `pgvector/pgvector` on Postgres 18 as a Kamal accessory on the staging server, reachable only on the `kamal` Docker network, with no public port.
- The server connects as a login that owns the database and has `CREATEROLE` but isn't a superuser, as on managed Postgres. An init script on the accessory creates the `vector` extension as superuser. A privilege problem then shows up on staging, not on the day of the move.
- The managed provider is chosen before Cloud opens to the public, so the move never carries real users' data. The move: stop `web` and `worker`, `pg_dump`, create the three `teimerr_*` roles on the target (they belong to the whole Postgres server, so a dump leaves them out), `pg_restore --no-owner`, change `DATABASE_URL`, deploy.

## Consequences

- 0.8 doesn't wait on a provider comparison, and staging costs one server.
- Upgrades, disk space and monitoring are ours. Postgres shares CPU and memory with the app; accessories aren't touched by deploys.
- Backups are ours too (0036). There is no point-in-time recovery, which is acceptable for staging and not for Cloud.
