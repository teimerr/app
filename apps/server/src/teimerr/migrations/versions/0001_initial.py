"""Roles, row-level security, and the Phase 0 tables.

Revision ID: 0001
Revises:
Create Date: 2026-11-18

Downgrading drops the tables and the function but keeps the roles, which every
database on the server shares, and the vector extension.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Roles are created once per server and shared by its databases (staging and
# production on one server, or the tests' databases). The login running the
# migration creates them, or an admin grants them to it beforehand.
_ROLES = """
DO $$
DECLARE
    role_name text;
BEGIN
    FOREACH role_name IN ARRAY ARRAY['teimerr_app', 'teimerr_system'] LOOP
        -- CREATE ROLE checks for CREATEROLE before it checks whether the role
        -- exists, so look first: a login without CREATEROLE may find them made.
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = role_name) THEN
            BEGIN
                EXECUTE format('CREATE ROLE %I NOLOGIN', role_name);
            EXCEPTION WHEN duplicate_object OR unique_violation THEN
                NULL;  -- another database's migration created it just now
            END;
        END IF;
        IF NOT pg_has_role(current_user, role_name, 'SET') THEN
            BEGIN
                EXECUTE format(
                    'GRANT %I TO %I WITH INHERIT FALSE, SET TRUE', role_name, current_user
                );
            EXCEPTION WHEN insufficient_privilege THEN
                RAISE EXCEPTION 'The login % can''t switch to the role %.', current_user, role_name
                    USING HINT = format(
                        'As a superuser, run: GRANT %I TO %I WITH INHERIT FALSE, SET TRUE',
                        role_name, current_user
                    );
            END;
        END IF;
    END LOOP;
END
$$
"""

# NULL when no user is set. After a transaction that set it ends, the setting
# reads as '' rather than NULL, hence NULLIF.
_APP_USER_ID = """
CREATE FUNCTION app_user_id() RETURNS uuid
    LANGUAGE sql STABLE PARALLEL SAFE
    AS $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$
"""

_TABLES = [
    """
    CREATE TABLE users (
        id uuid DEFAULT uuidv7() NOT NULL,
        email text NOT NULL,
        display_name text,
        role text DEFAULT 'member' NOT NULL,
        created_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_users PRIMARY KEY (id),
        CONSTRAINT ck_users_role CHECK (role IN ('admin', 'member'))
    )
    """,
    """
    CREATE TABLE user_settings (
        user_id uuid NOT NULL,
        timezone text DEFAULT 'UTC' NOT NULL,
        locale text DEFAULT 'en' NOT NULL,
        working_hours jsonb DEFAULT '{}'::jsonb NOT NULL,
        CONSTRAINT pk_user_settings PRIMARY KEY (user_id),
        CONSTRAINT fk_user_settings_user_id
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE auth_identities (
        id uuid DEFAULT uuidv7() NOT NULL,
        user_id uuid NOT NULL,
        provider text NOT NULL,
        issuer text NOT NULL,
        subject text NOT NULL,
        email text,
        created_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_auth_identities PRIMARY KEY (id),
        CONSTRAINT fk_auth_identities_user_id
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT uq_auth_identities_issuer_subject UNIQUE (issuer, subject),
        CONSTRAINT ck_auth_identities_provider CHECK (provider IN ('google', 'apple', 'oidc'))
    )
    """,
    "CREATE INDEX ix_auth_identities_user_id ON auth_identities (user_id)",
    """
    CREATE TABLE login_providers (
        id uuid DEFAULT uuidv7() NOT NULL,
        kind text NOT NULL,
        issuer text,
        client_id text NOT NULL,
        client_secret_ct bytea NOT NULL,
        key_version integer NOT NULL,
        updated_by uuid,
        updated_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_login_providers PRIMARY KEY (id),
        CONSTRAINT fk_login_providers_updated_by
            FOREIGN KEY (updated_by) REFERENCES users (id) ON DELETE SET NULL,
        CONSTRAINT uq_login_providers_kind UNIQUE (kind),
        CONSTRAINT ck_login_providers_kind CHECK (kind IN ('google', 'oidc')),
        CONSTRAINT ck_login_providers_issuer CHECK ((kind = 'oidc') = (issuer IS NOT NULL))
    )
    """,
    """
    CREATE TABLE invites (
        id uuid DEFAULT uuidv7() NOT NULL,
        created_by uuid NOT NULL,
        email text,
        code_hash bytea NOT NULL,
        expires_at timestamptz NOT NULL,
        used_by uuid,
        used_at timestamptz,
        created_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_invites PRIMARY KEY (id),
        CONSTRAINT fk_invites_created_by
            FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT fk_invites_used_by
            FOREIGN KEY (used_by) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT uq_invites_code_hash UNIQUE (code_hash),
        CONSTRAINT ck_invites_used CHECK ((used_by IS NULL) = (used_at IS NULL))
    )
    """,
    """
    CREATE TABLE device_sessions (
        id uuid DEFAULT uuidv7() NOT NULL,
        user_id uuid NOT NULL,
        client text NOT NULL,
        device_name text,
        refresh_hash bytea NOT NULL,
        family_id uuid NOT NULL,
        expires_at timestamptz NOT NULL,
        last_used_at timestamptz DEFAULT now() NOT NULL,
        revoked_at timestamptz,
        created_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_device_sessions PRIMARY KEY (id),
        CONSTRAINT fk_device_sessions_user_id
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT uq_device_sessions_refresh_hash UNIQUE (refresh_hash),
        CONSTRAINT uq_device_sessions_id_user_id UNIQUE (id, user_id),
        CONSTRAINT ck_device_sessions_client CHECK (client IN ('ios', 'android', 'web'))
    )
    """,
    "CREATE INDEX ix_device_sessions_user_id ON device_sessions (user_id)",
    """
    CREATE TABLE push_devices (
        id uuid DEFAULT uuidv7() NOT NULL,
        user_id uuid NOT NULL,
        session_id uuid NOT NULL,
        platform text NOT NULL,
        expo_token text NOT NULL,
        created_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_push_devices PRIMARY KEY (id),
        CONSTRAINT fk_push_devices_user_id
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT fk_push_devices_session_id_user_id
            FOREIGN KEY (session_id, user_id) REFERENCES device_sessions (id, user_id)
            ON DELETE CASCADE,
        CONSTRAINT uq_push_devices_session_id UNIQUE (session_id),
        CONSTRAINT ck_push_devices_platform CHECK (platform IN ('ios', 'android'))
    )
    """,
    "CREATE INDEX ix_push_devices_user_id ON push_devices (user_id)",
    """
    CREATE TABLE tasks (
        id uuid DEFAULT uuidv7() NOT NULL,
        user_id uuid NOT NULL,
        title text NOT NULL,
        status text DEFAULT 'open' NOT NULL,
        created_at timestamptz DEFAULT now() NOT NULL,
        updated_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_tasks PRIMARY KEY (id),
        CONSTRAINT fk_tasks_user_id FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT ck_tasks_status CHECK (status IN ('open', 'done'))
    )
    """,
    "CREATE INDEX ix_tasks_user_id ON tasks (user_id)",
]

_OWN_ROWS = "user_id = app_user_id()"
_IS_ADMIN = "EXISTS (SELECT 1 FROM users WHERE id = app_user_id() AND role = 'admin')"


def _row_level_security(
    table: str, *, app_using: str | None = None, app_check: str | None = None
) -> list[str]:
    """Force row-level security on `table`.

    teimerr_system gets every row. teimerr_app gets the rows `app_using`
    matches and may write the rows `app_check` matches; with neither, it has
    no policy and so no rows.
    """
    statements = [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY system_rows ON {table} TO teimerr_system USING (true) WITH CHECK (true)",
    ]
    if app_using is not None:
        check = app_check or app_using
        statements.append(
            f"CREATE POLICY app_rows ON {table} TO teimerr_app "
            f"USING ({app_using}) WITH CHECK ({check})"
        )
    return statements


_SECURITY = [
    *_row_level_security("users", app_using="id = app_user_id()"),
    *_row_level_security("user_settings", app_using=_OWN_ROWS),
    *_row_level_security("auth_identities", app_using=_OWN_ROWS),
    *_row_level_security("login_providers"),
    *_row_level_security(
        "invites", app_using=_IS_ADMIN, app_check=f"{_IS_ADMIN} AND created_by = app_user_id()"
    ),
    *_row_level_security("device_sessions", app_using=_OWN_ROWS),
    # A user may revoke their sessions but never bring one back. Restrictive
    # policies are AND'ed with the permissive one, so they only narrow it.
    """
    CREATE POLICY app_revoke_only ON device_sessions AS RESTRICTIVE FOR UPDATE TO teimerr_app
        USING (true) WITH CHECK (revoked_at IS NOT NULL)
    """,
    *_row_level_security("push_devices", app_using=_OWN_ROWS),
    *_row_level_security("tasks", app_using=_OWN_ROWS),
    # teimerr_app: what one user's requests and jobs need, and no more. Logins,
    # sessions and identities are written by the login flow as teimerr_system.
    # A user can't change their own role or email.
    "GRANT SELECT, DELETE ON users TO teimerr_app",
    "GRANT UPDATE (display_name) ON users TO teimerr_app",
    "GRANT SELECT, INSERT, UPDATE ON user_settings TO teimerr_app",
    "GRANT SELECT ON auth_identities TO teimerr_app",
    "GRANT SELECT, INSERT, DELETE ON invites TO teimerr_app",
    "GRANT SELECT ON device_sessions TO teimerr_app",
    "GRANT UPDATE (revoked_at) ON device_sessions TO teimerr_app",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON push_devices TO teimerr_app",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON tasks TO teimerr_app",
    """
    GRANT SELECT, INSERT, UPDATE, DELETE
        ON users, user_settings, auth_identities, login_providers, invites,
           device_sessions, push_devices, tasks
        TO teimerr_system
    """,
]


def upgrade() -> None:
    op.execute(_ROLES)
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(_APP_USER_ID)
    for statement in [*_TABLES, *_SECURITY]:
        op.execute(statement)


def downgrade() -> None:
    op.execute(
        "DROP TABLE tasks, push_devices, device_sessions, invites, login_providers, "
        "auth_identities, user_settings, users"
    )
    op.execute("DROP FUNCTION app_user_id()")
