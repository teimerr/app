"""The job queue's schema: what Procrastinate expects, and who may touch it (decision 0023)."""

from collections.abc import Generator
from importlib.metadata import version

import psycopg
import pytest
from procrastinate.schema import SchemaManager

from support import create_database, drop_database
from teimerr.db.database import APP_ROLE, QUEUE_ROLE, QUEUE_SCHEMA, SYSTEM_ROLE

pytestmark = pytest.mark.db

# What teimerr_app and teimerr_system may do in the queue: add a job, which a
# trigger records as an event, and read back its ID. The queueing lock is
# readable so Postgres names it when a coalesced job is already waiting.
QUEUEING_PRIVILEGES = {
    "procrastinate_jobs": {"INSERT", "SELECT (id)", "SELECT (queueing_lock)"},
    "procrastinate_events": {"INSERT"},
    "procrastinate_jobs_id_seq": {"USAGE"},
    "procrastinate_events_id_seq": {"USAGE"},
}

# The schema as Postgres describes it, one row per object.
_DESCRIBE = """
SELECT 'column', c.relname || '.' || a.attname,
       format_type(a.atttypid, a.atttypmod) || CASE WHEN a.attnotnull THEN ' not null' ELSE '' END
       || coalesce(' default ' || pg_get_expr(d.adbin, d.adrelid), '')
       || CASE WHEN a.attidentity <> '' THEN ' identity ' || a.attidentity::text ELSE '' END
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE c.relnamespace = %(schema)s::regnamespace AND c.relkind IN ('r', 'p', 'c')
  AND a.attnum > 0 AND NOT a.attisdropped
UNION ALL
SELECT 'index', c.relname, pg_get_indexdef(c.oid)
FROM pg_class c WHERE c.relnamespace = %(schema)s::regnamespace AND c.relkind = 'i'
UNION ALL
SELECT 'constraint', conrelid::regclass::text || '.' || conname, pg_get_constraintdef(oid)
FROM pg_constraint WHERE connamespace = %(schema)s::regnamespace
UNION ALL
SELECT 'function', p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')',
       pg_get_function_result(p.oid) || ' ' || p.prosrc
FROM pg_proc p WHERE p.pronamespace = %(schema)s::regnamespace
UNION ALL
SELECT 'trigger', t.tgname, pg_get_triggerdef(t.oid)
FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
WHERE c.relnamespace = %(schema)s::regnamespace AND NOT t.tgisinternal
UNION ALL
SELECT 'enum', t.typname, string_agg(e.enumlabel, ',' ORDER BY e.enumsortorder)
FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid
WHERE t.typnamespace = %(schema)s::regnamespace GROUP BY t.typname
ORDER BY 1, 2
"""


def _describe(url: str) -> list[tuple[str, str, str]]:
    with psycopg.connect(url) as conn:
        return conn.execute(_DESCRIBE, {"schema": QUEUE_SCHEMA}).fetchall()


@pytest.fixture(scope="module")
def procrastinates_own_schema(database_url: str) -> Generator[str]:
    """A database with the installed Procrastinate's schema.sql in the `procrastinate` schema."""
    url = create_database(database_url)
    try:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(f"CREATE SCHEMA {QUEUE_SCHEMA}")
            conn.execute(f"SET search_path = {QUEUE_SCHEMA}")
            conn.execute(SchemaManager.get_schema())
        yield url
    finally:
        drop_database(database_url, url)


def test_the_migrations_build_the_installed_procrastinates_schema(
    migrated_database_url: str, procrastinates_own_schema: str
) -> None:
    ours, theirs = _describe(migrated_database_url), _describe(procrastinates_own_schema)

    assert ours == theirs, (
        f"Procrastinate {version('procrastinate')} expects a different schema than the "
        "migrations build. Add a migration that runs its files in procrastinate/sql/migrations/ "
        "newer than the version the last queue migration applied, with the search path set to "
        f"{QUEUE_SCHEMA} as in 0003_job_queue.py. Differences: "
        f"{sorted(set(ours) ^ set(theirs))}"
    )


def _queue_privileges(conn: psycopg.Connection, role: str) -> dict[str, set[str]]:
    rows = conn.execute(
        """
        SELECT c.relname, p.privilege
        FROM pg_class c
        CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE',
                                'REFERENCES', 'TRIGGER', 'MAINTAIN']) AS p(privilege)
        WHERE c.relnamespace = %(schema)s::regnamespace AND c.relkind IN ('r', 'p')
          AND has_table_privilege(%(role)s, c.oid, p.privilege)
        UNION ALL
        SELECT c.relname, p.privilege || ' (' || a.attname || ')'
        FROM pg_class c
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
        CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'REFERENCES']) AS p(privilege)
        WHERE c.relnamespace = %(schema)s::regnamespace AND c.relkind IN ('r', 'p')
          AND has_column_privilege(%(role)s, c.oid, a.attnum, p.privilege)
          AND NOT has_table_privilege(%(role)s, c.oid, p.privilege)
        UNION ALL
        SELECT c.relname, p.privilege
        FROM pg_class c
        CROSS JOIN unnest(ARRAY['USAGE', 'SELECT', 'UPDATE']) AS p(privilege)
        WHERE c.relnamespace = %(schema)s::regnamespace AND c.relkind = 'S'
          AND has_sequence_privilege(%(role)s, c.oid, p.privilege)
        """,
        {"schema": QUEUE_SCHEMA, "role": role},
    ).fetchall()
    granted: dict[str, set[str]] = {}
    for table, privilege in rows:
        granted.setdefault(str(table), set()).add(str(privilege))
    return granted


@pytest.mark.parametrize("role", [APP_ROLE, SYSTEM_ROLE])
def test_users_and_system_work_may_only_queue_jobs(migrated_database_url: str, role: str) -> None:
    with psycopg.connect(migrated_database_url) as conn:
        assert _queue_privileges(conn, role) == QUEUEING_PRIVILEGES, (
            f"{role} may add jobs to the queue and nothing else; job arguments of other "
            "users stay out of its reach"
        )


_RUNS_THE_QUEUE = {"SELECT", "INSERT", "UPDATE", "DELETE"}
_USES_SEQUENCES = {"USAGE", "SELECT", "UPDATE"}


def _queue_objects(conn: psycopg.Connection) -> dict[str, str]:
    rows = conn.execute(
        "SELECT relname, relkind::text FROM pg_class "
        "WHERE relnamespace = %s::regnamespace AND relkind IN ('r', 'p', 'S')",
        (QUEUE_SCHEMA,),
    ).fetchall()
    return {str(name): str(kind) for name, kind in rows}


def _runs_everything(conn: psycopg.Connection) -> dict[str, set[str]]:
    return {
        name: _USES_SEQUENCES if kind == "S" else _RUNS_THE_QUEUE
        for name, kind in _queue_objects(conn).items()
    }


def test_the_queue_role_runs_the_queue_and_reaches_nothing_else(
    migrated_database_url: str,
) -> None:
    with psycopg.connect(migrated_database_url) as conn:
        in_queue = _queue_privileges(conn, QUEUE_ROLE)
        expected = _runs_everything(conn)
        outside = conn.execute(
            """
            SELECT n.nspname || '.' || c.relname FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind IN ('r', 'p', 'S') AND n.nspname NOT IN (%s, 'pg_catalog')
              AND n.nspname NOT LIKE 'pg_toast%%' AND n.nspname <> 'information_schema'
              AND (has_table_privilege(%s, c.oid, 'SELECT, INSERT, UPDATE, DELETE')
                   OR (c.relkind = 'S' AND has_sequence_privilege(%s, c.oid, 'USAGE')))
            """,
            (QUEUE_SCHEMA, QUEUE_ROLE, QUEUE_ROLE),
        ).fetchall()

    assert in_queue == expected
    assert outside == [], f"{QUEUE_ROLE} reaches tables outside the queue: {outside}"


def test_tables_a_later_migration_adds_reach_the_queue_role(fresh_url: str) -> None:
    with psycopg.connect(fresh_url) as conn:
        # As the migrating login, the way a later revision would add them.
        conn.execute(f"CREATE TABLE {QUEUE_SCHEMA}.added_later (id bigserial PRIMARY KEY)")
        privileges = _queue_privileges(conn, QUEUE_ROLE)

    assert privileges["added_later"] == _RUNS_THE_QUEUE
    assert privileges["added_later_id_seq"] == _USES_SEQUENCES
