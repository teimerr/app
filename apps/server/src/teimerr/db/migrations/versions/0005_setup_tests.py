"""The login provider a setup code is testing.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-19

The setup screen (Phase 0.7) sends the provider the admin entered, then signs
in through it. The provider waits on its setup code's row until that test
sign-in succeeds, with the client secret encrypted by the instance key, as in
login_providers. Only teimerr_system reads setup codes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE setup_codes
            ADD COLUMN test_kind text,
            ADD COLUMN test_issuer text,
            ADD COLUMN test_client_id text,
            ADD COLUMN test_client_secret_ct bytea,
            ADD COLUMN test_key_version integer,
            ADD CONSTRAINT ck_setup_codes_test_kind CHECK (test_kind IN ('google', 'oidc')),
            ADD CONSTRAINT ck_setup_codes_test_provider CHECK (
                (test_kind IS NULL) = (test_client_id IS NULL)
                AND (test_kind IS NULL) = (test_client_secret_ct IS NULL)
                AND (test_kind IS NULL) = (test_key_version IS NULL)
                AND (test_issuer IS NULL OR test_kind = 'oidc')
            )
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE setup_codes
            DROP CONSTRAINT ck_setup_codes_test_provider,
            DROP CONSTRAINT ck_setup_codes_test_kind,
            DROP COLUMN test_key_version,
            DROP COLUMN test_client_secret_ct,
            DROP COLUMN test_client_id,
            DROP COLUMN test_issuer,
            DROP COLUMN test_kind
        """
    )
