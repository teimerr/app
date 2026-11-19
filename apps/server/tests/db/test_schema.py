"""Schema conventions, checked on the migrated database.

CLAUDE.md, "Multi-user rules". These read Postgres's catalog, so they check
what the migrations built, whatever a model says.
"""

from collections.abc import Generator

import psycopg
import pytest

from teimerr.db.database import APP_ROLE, QUEUE_ROLE, SYSTEM_ROLE

pytestmark = pytest.mark.db

# Every other table has a user_id column. These don't, and this is why each is safe.
WITHOUT_USER_ID = {
    "users": "the user itself: teimerr_app's policy matches id = app_user_id()",
    "login_providers": "instance settings: teimerr_app has no policy and no privileges",
    "invites": "instance-wide: teimerr_app's policy matches only for admins",
    "setup_codes": "instance settings: teimerr_app has no policy and no privileges",
    "rate_limits": "keyed hashes of addresses: teimerr_app has no policy and no privileges",
}
# Alembic's bookkeeping. teimerr_app has no privileges on it.
OUTSIDE_THE_APP = {"alembic_version"}

OWN_ROWS = "(user_id = app_user_id())"

# What teimerr_app may do, table by table; tables not listed get nothing.
APP_PRIVILEGES = {
    # A user reads and renames their account and may delete it. Role and email
    # change only through the login flow and admin actions, as teimerr_system.
    "users": {"SELECT", "DELETE", "UPDATE (display_name)"},
    "user_settings": {"SELECT", "INSERT", "UPDATE"},
    # Only the login flow links identities. A user who could insert one could
    # claim someone else's unused Google account, who would then sign in to theirs.
    "auth_identities": {"SELECT"},
    # Admins only, by policy. Redemption is teimerr_system's.
    "invites": {"SELECT", "INSERT", "DELETE"},
    # Sessions are made and refreshed by the login flow; a user may revoke one.
    "device_sessions": {"SELECT", "UPDATE (revoked_at)"},
    # refresh_tokens and oauth_codes: nothing. Only the login flow reads or writes them.
    # Registration writes tokens as teimerr_system, since it moves a token away
    # from another user's session. A user's requests and jobs read and delete.
    "push_devices": {"SELECT", "DELETE"},
    "tasks": {"SELECT", "INSERT", "UPDATE", "DELETE"},
}


@pytest.fixture(scope="module")
def catalog(migrated_database_url: str) -> Generator[psycopg.Connection]:
    with psycopg.connect(migrated_database_url) as conn:
        yield conn


def _rows(
    conn: psycopg.Connection, query: str, *params: object, **named: object
) -> list[tuple[object, ...]]:
    return conn.execute(query, named or params).fetchall()  # pyright: ignore[reportArgumentType]


def _tables(conn: psycopg.Connection) -> list[str]:
    rows = _rows(
        conn,
        """
        SELECT relname FROM pg_class
        WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p')
        ORDER BY relname
        """,
    )
    return [str(name) for (name,) in rows if name not in OUTSIDE_THE_APP]


def _user_tables(conn: psycopg.Connection) -> list[str]:
    """Tables with a user_id column."""
    return [table for table in _tables(conn) if _attnum(conn, table, "user_id") is not None]


def _attnum(conn: psycopg.Connection, table: str, column: str) -> int | None:
    rows = _rows(
        conn,
        "SELECT attnum FROM pg_attribute WHERE attrelid = %s::regclass AND attname = %s",
        table,
        column,
    )
    return int(str(rows[0][0])) if rows else None


def test_tables_without_user_id_are_listed_with_a_reason(catalog: psycopg.Connection) -> None:
    without = {table for table in _tables(catalog) if table not in _user_tables(catalog)}

    assert without == set(WITHOUT_USER_ID), (
        "A table holding user data needs user_id … references users on delete cascade. "
        "If a new table really has none, add it to WITHOUT_USER_ID with the reason it is "
        f"safe. Unlisted: {sorted(without - set(WITHOUT_USER_ID))}, "
        f"stale: {sorted(set(WITHOUT_USER_ID) - without)}"
    )


def test_every_table_forces_row_level_security(catalog: psycopg.Connection) -> None:
    rows = _rows(
        catalog,
        """
        SELECT relname FROM pg_class
        WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p')
          AND NOT (relrowsecurity AND relforcerowsecurity)
        """,
    )
    missing = {str(name) for (name,) in rows} - OUTSIDE_THE_APP

    assert not missing, (
        f"{sorted(missing)}: run ALTER TABLE … ENABLE and FORCE ROW LEVEL SECURITY in the "
        "migration that creates the table (see 0001_initial.py)"
    )


def test_every_table_has_a_policy_for_the_system_role(catalog: psycopg.Connection) -> None:
    rows = _rows(catalog, "SELECT tablename FROM pg_policies WHERE %s = ANY(roles)", SYSTEM_ROLE)
    covered = {str(name) for (name,) in rows}

    assert set(_tables(catalog)) <= covered, (
        f"{sorted(set(_tables(catalog)) - covered)} have no policy for {SYSTEM_ROLE}, "
        "so cross-user work can't reach them"
    )


def test_no_policy_applies_to_every_role(catalog: psycopg.Connection) -> None:
    # A policy for PUBLIC would also apply to teimerr_app, and policies of one
    # kind are OR'ed together.
    rows = _rows(
        catalog, "SELECT tablename, policyname FROM pg_policies WHERE 'public' = ANY(roles)"
    )

    assert rows == [], f"Name the role each policy is for: {rows}"


def test_user_tables_limit_the_app_role_to_its_own_rows(catalog: psycopg.Connection) -> None:
    for table in _user_tables(catalog):
        policies = _rows(
            catalog,
            """
            SELECT cmd, qual, with_check FROM pg_policies
            WHERE tablename = %s AND %s = ANY(roles) AND permissive = 'PERMISSIVE'
            """,
            table,
            APP_ROLE,
        )

        # Restrictive policies may narrow it further; permissive ones would widen it.
        assert policies == [("ALL", OWN_ROWS, OWN_ROWS)], (
            f"{table}: {APP_ROLE} needs exactly one permissive policy, USING and WITH CHECK "
            f"{OWN_ROWS}; narrow it with AS RESTRICTIVE policies. Found {policies}"
        )


def test_user_id_references_users_on_delete_cascade(catalog: psycopg.Connection) -> None:
    for table in _user_tables(catalog):
        user_id = _attnum(catalog, table, "user_id")
        not_null = _rows(
            catalog,
            "SELECT attnotnull FROM pg_attribute WHERE attrelid = %s::regclass AND attnum = %s",
            table,
            user_id,
        )
        cascades = _rows(
            catalog,
            """
            SELECT 1 FROM pg_constraint
            WHERE conrelid = %s::regclass AND contype = 'f' AND confrelid = 'users'::regclass
              AND conkey = ARRAY[%s]::int2[] AND confdeltype = 'c'
            """,
            table,
            user_id,
        )

        assert not_null == [(True,)], f"{table}.user_id must be NOT NULL"
        assert cascades, (
            f"{table}.user_id needs REFERENCES users (id) ON DELETE CASCADE, so deleting "
            "an account deletes its rows"
        )


def test_user_id_leads_an_index(catalog: psycopg.Connection) -> None:
    for table in _user_tables(catalog):
        leading = _rows(
            catalog,
            "SELECT 1 FROM pg_index WHERE indrelid = %s::regclass AND indkey[0] = %s",
            table,
            _attnum(catalog, table, "user_id"),
        )

        assert leading, (
            f"{table} needs an index that starts with user_id: every query and every "
            "row-level-security check filters on it"
        )


def test_foreign_keys_between_user_tables_include_user_id(catalog: psycopg.Connection) -> None:
    user_tables = _user_tables(catalog)
    rows = _rows(
        catalog,
        """
        SELECT conname, conrelid::regclass::text, confrelid::regclass::text,
               ARRAY(SELECT a.attname::text
                     FROM unnest(conkey) WITH ORDINALITY AS k(attnum, position)
                     JOIN pg_attribute a ON a.attrelid = conrelid AND a.attnum = k.attnum
                     ORDER BY k.position),
               ARRAY(SELECT a.attname::text
                     FROM unnest(confkey) WITH ORDINALITY AS k(attnum, position)
                     JOIN pg_attribute a ON a.attrelid = confrelid AND a.attnum = k.attnum
                     ORDER BY k.position)
        FROM pg_constraint
        WHERE contype = 'f' AND connamespace = 'public'::regnamespace
        """,
    )
    for name, table, referenced, columns, referenced_columns in rows:
        if table not in user_tables or referenced not in user_tables:
            continue
        pairs = set(zip(columns, referenced_columns, strict=True))  # pyright: ignore[reportArgumentType]

        assert ("user_id", "user_id") in pairs, (
            f"{name}: a key from {table} to {referenced} must include user_id on both sides, "
            f"as in FOREIGN KEY (…, user_id) REFERENCES {referenced} (…, user_id). Otherwise a "
            "row can point at another user's row."
        )


def test_keys_come_from_uuidv7(catalog: psycopg.Connection) -> None:
    rows = _rows(
        catalog,
        """
        SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod),
               pg_get_expr(d.adbin, d.adrelid), a.attidentity
        FROM pg_index i
        JOIN pg_class c ON c.oid = i.indrelid
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE i.indisprimary AND c.relnamespace = 'public'::regnamespace
        """,
    )
    for table, column, type_, default, identity in rows:
        if table in OUTSIDE_THE_APP:
            continue
        assert type_ == "uuid", f"{table}.{column}: keys are uuid, not {type_}"
        assert identity == "", f"{table}.{column}: keys come from uuidv7(), not an identity"
        if column == "id":
            assert default == "uuidv7()", f"{table}.id needs DEFAULT uuidv7()"

    sequences = _rows(
        catalog,
        "SELECT relname FROM pg_class "
        "WHERE relkind = 'S' AND relnamespace = 'public'::regnamespace",
    )
    assert sequences == [], f"Keys come from uuidv7(), not sequences: {sequences}"


def test_column_types_follow_the_conventions(catalog: psycopg.Connection) -> None:
    rows = _rows(
        catalog,
        """
        SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod)
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
          AND a.attnum > 0 AND NOT a.attisdropped
        """,
    )
    wrong = {
        "json": "jsonb",
        "timestamp without time zone": "timestamptz",
        "time without time zone": "a timestamptz, or text for a time of day in a user's zone",
    }
    for table, column, type_ in rows:
        if table in OUTSIDE_THE_APP:
            continue
        assert type_ not in wrong, f"{table}.{column}: use {wrong[str(type_)]}, not {type_}"
        assert not str(type_).startswith("character"), (
            f"{table}.{column}: use text (with a CHECK if it needs a limit), not {type_}"
        )

    # Procrastinate's enums live in its own schema (decision 0023).
    enums = _rows(
        catalog,
        "SELECT typname FROM pg_type WHERE typtype = 'e' AND typnamespace = 'public'::regnamespace",
    )
    assert enums == [], f"States are text with a CHECK constraint, not enum types: {enums}"


def test_runtime_roles_have_no_special_powers(catalog: psycopg.Connection) -> None:
    rows = _rows(
        catalog,
        """
        SELECT rolname, rolsuper, rolbypassrls, rolcanlogin, rolcreaterole, rolcreatedb
        FROM pg_roles WHERE rolname IN (%s, %s, %s) ORDER BY rolname
        """,
        APP_ROLE,
        QUEUE_ROLE,
        SYSTEM_ROLE,
    )

    # teimerr_system reaches every row through its policies, not BYPASSRLS, so
    # nothing outside the policies (a new table without one) is open to it.
    assert rows == [
        (APP_ROLE, False, False, False, False, False),
        (QUEUE_ROLE, False, False, False, False, False),
        (SYSTEM_ROLE, False, False, False, False, False),
    ]


def test_the_app_role_has_exactly_the_privileges_listed(catalog: psycopg.Connection) -> None:
    rows = _rows(
        catalog,
        """
        SELECT c.relname, p.privilege
        FROM pg_class c
        CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE',
                                'REFERENCES', 'TRIGGER', 'MAINTAIN']) AS p(privilege)
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
          AND has_table_privilege(%(role)s, c.oid, p.privilege)
        UNION ALL
        SELECT c.relname, p.privilege || ' (' || a.attname || ')'
        FROM pg_class c
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
        CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'REFERENCES']) AS p(privilege)
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
          AND has_column_privilege(%(role)s, c.oid, a.attnum, p.privilege)
          AND NOT has_table_privilege(%(role)s, c.oid, p.privilege)
        """,
        role=APP_ROLE,
    )
    granted: dict[str, set[str]] = {}
    for table, privilege in rows:
        granted.setdefault(str(table), set()).add(str(privilege))

    assert granted == APP_PRIVILEGES, (
        f"{APP_ROLE}'s privileges changed. Row-level security limits which rows it "
        "reaches; these grants limit what it may do with them. Update APP_PRIVILEGES "
        "on purpose, with the reason, if the change is meant."
    )
