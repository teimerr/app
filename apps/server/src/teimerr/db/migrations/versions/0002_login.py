"""Login: refresh tokens, authorization codes, setup codes and rate limits.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-18

A device session keeps one ID for its whole life, and its refresh tokens move
to their own table, so that every token it was ever given can be recognized
when it comes back (decision 0021). `device_sessions` loses `refresh_hash` and
`family_id`, which held only the current token.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OWN_ROWS = "user_id = app_user_id()"

_UPGRADE = [
    "ALTER TABLE device_sessions DROP CONSTRAINT uq_device_sessions_refresh_hash",
    "ALTER TABLE device_sessions DROP COLUMN refresh_hash, DROP COLUMN family_id",
    """
    CREATE TABLE refresh_tokens (
        id uuid DEFAULT uuidv7() NOT NULL,
        user_id uuid NOT NULL,
        session_id uuid NOT NULL,
        token_hash bytea NOT NULL,
        used_at timestamptz,
        created_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_refresh_tokens PRIMARY KEY (id),
        CONSTRAINT fk_refresh_tokens_user_id
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT fk_refresh_tokens_session_id_user_id
            FOREIGN KEY (session_id, user_id) REFERENCES device_sessions (id, user_id)
            ON DELETE CASCADE,
        CONSTRAINT uq_refresh_tokens_token_hash UNIQUE (token_hash)
    )
    """,
    "CREATE INDEX ix_refresh_tokens_user_id ON refresh_tokens (user_id)",
    "CREATE INDEX ix_refresh_tokens_session_id ON refresh_tokens (session_id)",
    """
    CREATE TABLE oauth_codes (
        id uuid DEFAULT uuidv7() NOT NULL,
        user_id uuid NOT NULL,
        code_hash bytea NOT NULL,
        client_id text NOT NULL,
        redirect_uri text NOT NULL,
        code_challenge text NOT NULL,
        code_challenge_method text NOT NULL,
        expires_at timestamptz NOT NULL,
        created_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_oauth_codes PRIMARY KEY (id),
        CONSTRAINT fk_oauth_codes_user_id
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT uq_oauth_codes_code_hash UNIQUE (code_hash),
        CONSTRAINT ck_oauth_codes_code_challenge_method CHECK (code_challenge_method IN ('S256'))
    )
    """,
    "CREATE INDEX ix_oauth_codes_user_id ON oauth_codes (user_id)",
    """
    CREATE TABLE setup_codes (
        id uuid DEFAULT uuidv7() NOT NULL,
        code_hash bytea NOT NULL,
        purpose text NOT NULL,
        created_by uuid,
        expires_at timestamptz NOT NULL,
        used_at timestamptz,
        created_at timestamptz DEFAULT now() NOT NULL,
        CONSTRAINT pk_setup_codes PRIMARY KEY (id),
        CONSTRAINT fk_setup_codes_created_by
            FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE CASCADE,
        CONSTRAINT uq_setup_codes_code_hash UNIQUE (code_hash),
        CONSTRAINT ck_setup_codes_purpose CHECK (purpose IN ('start', 'cli', 'admin')),
        CONSTRAINT ck_setup_codes_created_by CHECK ((purpose = 'admin') = (created_by IS NOT NULL))
    )
    """,
    """
    CREATE TABLE rate_limits (
        id uuid DEFAULT uuidv7() NOT NULL,
        bucket bytea NOT NULL,
        window_start timestamptz NOT NULL,
        hits integer NOT NULL,
        CONSTRAINT pk_rate_limits PRIMARY KEY (id),
        CONSTRAINT uq_rate_limits_bucket_window_start UNIQUE (bucket, window_start)
    )
    """,
    "CREATE INDEX ix_rate_limits_window_start ON rate_limits (window_start)",
]


def _row_level_security(table: str, *, own_rows: bool) -> list[str]:
    """As in 0001: teimerr_system gets every row, teimerr_app its own rows or none."""
    statements = [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY system_rows ON {table} TO teimerr_system USING (true) WITH CHECK (true)",
    ]
    if own_rows:
        statements.append(
            f"CREATE POLICY app_rows ON {table} TO teimerr_app "
            f"USING ({_OWN_ROWS}) WITH CHECK ({_OWN_ROWS})"
        )
    return statements


# The login flow writes all four as teimerr_system; teimerr_app gets no
# privileges on them. Refresh tokens and codes are the user's, so the app role
# has its usual own-rows policy, which matters only if a grant is ever added.
_SECURITY = [
    *_row_level_security("refresh_tokens", own_rows=True),
    *_row_level_security("oauth_codes", own_rows=True),
    *_row_level_security("setup_codes", own_rows=False),
    *_row_level_security("rate_limits", own_rows=False),
    """
    GRANT SELECT, INSERT, UPDATE, DELETE
        ON refresh_tokens, oauth_codes, setup_codes, rate_limits
        TO teimerr_system
    """,
]


def upgrade() -> None:
    for statement in [*_UPGRADE, *_SECURITY]:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE rate_limits, setup_codes, oauth_codes, refresh_tokens")
    # Existing sessions get placeholder values; their refresh tokens are gone,
    # so they end at the next refresh either way.
    op.execute(
        "ALTER TABLE device_sessions "
        "ADD COLUMN refresh_hash bytea NOT NULL DEFAULT uuid_send(uuidv7()), "
        "ADD COLUMN family_id uuid NOT NULL DEFAULT uuidv7()"
    )
    op.execute(
        "ALTER TABLE device_sessions "
        "ALTER COLUMN refresh_hash DROP DEFAULT, ALTER COLUMN family_id DROP DEFAULT"
    )
    op.execute(
        "ALTER TABLE device_sessions "
        "ADD CONSTRAINT uq_device_sessions_refresh_hash UNIQUE (refresh_hash)"
    )
