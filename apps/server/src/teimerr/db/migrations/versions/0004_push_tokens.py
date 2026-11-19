"""Push tokens: one device each, written only by registration.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-19

An Expo push token belongs to one device session. Registering it under
another session moves it there (`teimerr.services.push`), so a phone that
changes accounts stops getting the previous account's notifications. That
move crosses users, so registration runs as teimerr_system, and teimerr_app
keeps only what a user's requests and jobs need: reading their tokens and
deleting them.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE push_devices ADD CONSTRAINT uq_push_devices_expo_token UNIQUE (expo_token)"
    )
    op.execute("REVOKE INSERT, UPDATE ON push_devices FROM teimerr_app")


def downgrade() -> None:
    op.execute("GRANT INSERT, UPDATE ON push_devices TO teimerr_app")
    op.execute("ALTER TABLE push_devices DROP CONSTRAINT uq_push_devices_expo_token")
