# 0017. One database login, two runtime roles, and policies for both

- Status: accepted
- Date: 2026-11-18

## Context

The plan gives the database three roles: an owner that runs migrations, `app` for one user's work with row-level security forced, and `system` for cross-user work. Self-hosters set one `DATABASE_URL`, often a container's superuser; the hosted instance gets a managed Postgres admin that can create roles but isn't a superuser and may not be allowed to grant `BYPASSRLS`. A superuser ignores row-level security altogether, so whatever role a connection falls back to decides whether a forgotten scope leaks every user's rows.

## Decision

- **One login.** The login in `DATABASE_URL` owns the schema and runs `teimerr migrate`. The first migration creates `teimerr_app` and `teimerr_system` as roles without login and grants them to that login with `SET`, not `INHERIT`.
- **Connections start as `teimerr_app` with no user.** The runtime engine sets `role=teimerr_app` in each connection's startup options. A query outside a scoped session sees no rows and can't write any.
- **Sessions set their scope on every transaction.** `Database.user_session()` sets `role` to `teimerr_app` and `app.user_id` to the user, `Database.system_session()` sets `role` to `teimerr_system`, both with `set_config(…, true)` in one statement. It runs in an `after_begin` hook, so a commit inside the block keeps the scope, and it ends with the transaction.
- **`teimerr_system` reaches rows through policies, not `BYPASSRLS`.** Every table has a `USING (true)` policy for it. That works on managed Postgres, and a new table without policies stays closed to it too.
- **Privileges are narrow.** `teimerr_app` can't write identities, logins or sessions, or change a user's role or email; those writes go through the login flow as `teimerr_system`. Where a grant is still too wide, a restrictive policy narrows it: a user may revoke a session but never restore one. Each user table has exactly one permissive policy for `teimerr_app`.

## Consequences

- Self-hosters configure one URL. The runtime holds credentials that could switch back to the owner; only `teimerr.db` and the migrations may switch roles, and a test enforces that.
- `DATABASE_URL` can't go through a connection pooler, which live updates rule out anyway.
- Roles belong to the Postgres server, so databases on one server share them. A login that didn't create them needs a superuser's `GRANT`; the migration prints it.
- Every new table needs a policy for each role and a line in the privilege list; the schema and cross-user tests fail until it has them.
- A separate migration login (`MIGRATE_DATABASE_URL`) can be added later if the runtime should hold no owner credentials.
