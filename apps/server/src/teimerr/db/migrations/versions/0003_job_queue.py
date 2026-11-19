"""The job queue: Procrastinate's schema, and the role that runs it.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-18

Procrastinate's tables, functions and types go into a schema of their own,
`procrastinate`, so that `public` holds only Teimerr's tables and its
conventions (uuidv7 keys, no enums, row-level security) stay checkable there
(decision 0023). The SQL is Procrastinate 3.11.0's `schema.sql`, kept next to
the migrations so this revision never changes. When the installed Procrastinate
changes its schema, test_job_queue fails until a new revision applies its
migrations from `procrastinate/sql/migrations/`.

Who may do what in the queue:

- `teimerr_queue`, a new role, is Procrastinate's own: it fetches and finishes
  jobs and keeps the worker heartbeats. It has no privileges in `public`.
- `teimerr_app` and `teimerr_system` may only add jobs, so a request or a job
  can queue one in its own transaction. Of other jobs they see only the ID
  and the queueing lock, not the arguments.

Downgrading drops the schema and keeps the role, which every database on the
server shares.
"""

from collections.abc import Sequence
from importlib import resources

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PROCRASTINATE_SCHEMA = "procrastinate-3.11.0.sql"

# As in 0001: created once per server, and the migrating login may switch to it.
_ROLE = """
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'teimerr_queue') THEN
        BEGIN
            CREATE ROLE teimerr_queue NOLOGIN;
        EXCEPTION WHEN duplicate_object OR unique_violation THEN
            NULL;  -- another database's migration created it just now
        END;
    END IF;
    IF NOT pg_has_role(current_user, 'teimerr_queue', 'SET') THEN
        BEGIN
            EXECUTE format(
                'GRANT teimerr_queue TO %I WITH INHERIT FALSE, SET TRUE', current_user
            );
        EXCEPTION WHEN insufficient_privilege THEN
            RAISE EXCEPTION 'The login % can''t switch to the role teimerr_queue.', current_user
                USING HINT = format(
                    'As a superuser, run: GRANT teimerr_queue TO %I WITH INHERIT FALSE, SET TRUE',
                    current_user
                );
        END;
    END IF;
END
$$
"""

_GRANTS = [
    "GRANT USAGE ON SCHEMA procrastinate TO teimerr_queue, teimerr_app, teimerr_system",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA procrastinate TO teimerr_queue",
    "GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA procrastinate TO teimerr_queue",
    # Tables and sequences that later revisions add from Procrastinate's own
    # migrations reach teimerr_queue too, when the same login creates them.
    """
    ALTER DEFAULT PRIVILEGES IN SCHEMA procrastinate
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO teimerr_queue
    """,
    """
    ALTER DEFAULT PRIVILEGES IN SCHEMA procrastinate
        GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO teimerr_queue
    """,
    # Queueing a job inserts it, and its 'deferred' event from a trigger, and
    # reads back its id. A coalesced job that is already waiting fails on the
    # queueing lock's unique index, and Postgres names the duplicate key only
    # to a role that may read it: Procrastinate needs that name. The lock holds
    # a job name and a user ID, never content. Nothing else of the queue,
    # such as other jobs' arguments, is visible to these roles.
    """
    GRANT INSERT ON procrastinate.procrastinate_jobs, procrastinate.procrastinate_events
        TO teimerr_app, teimerr_system
    """,
    """
    GRANT SELECT (id, queueing_lock) ON procrastinate.procrastinate_jobs
        TO teimerr_app, teimerr_system
    """,
    """
    GRANT USAGE
        ON SEQUENCE procrastinate.procrastinate_jobs_id_seq,
                    procrastinate.procrastinate_events_id_seq
        TO teimerr_app, teimerr_system
    """,
]


def upgrade() -> None:
    op.execute(_ROLE)
    op.execute("CREATE SCHEMA procrastinate")
    schema_sql = (
        resources.files("teimerr.db.migrations") / "sql" / _PROCRASTINATE_SCHEMA
    ).read_text(encoding="utf-8")
    # Procrastinate's SQL names nothing with a schema; for this transaction,
    # everything it creates goes into `procrastinate`. exec_driver_sql hands
    # the script to psycopg without reading `:x` as a parameter, as text()
    # would; psycopg still reads `%`, so it is doubled.
    bind = op.get_bind()
    previous = bind.exec_driver_sql("SELECT current_setting('search_path')").scalar_one()
    bind.exec_driver_sql("SELECT set_config('search_path', 'procrastinate', true)")
    bind.exec_driver_sql(schema_sql.replace("%", "%%"))
    bind.exec_driver_sql(
        "SELECT set_config('search_path', %(previous)s, true)", {"previous": previous}
    )
    for statement in _GRANTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP SCHEMA procrastinate CASCADE")
