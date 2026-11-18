"""Alembic's entry point, for `teimerr migrate` and for authoring revisions.

It connects as the login in DATABASE_URL, without the runtime's teimerr_app
role, and runs all pending revisions in one transaction under an advisory
lock, so two `migrate` runs started together (Compose, a deploy hook) can't
interleave.
"""

import asyncio

from alembic import context
from sqlalchemy import Connection, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from teimerr.db.models import Base
from teimerr.settings import Settings

# Any constant; only `teimerr migrate` takes this lock.
_MIGRATION_LOCK = 0x7465696D  # "teim"


def _database_url() -> URL:
    url = context.config.attributes.get("database_url")
    return url if isinstance(url, URL) else Settings.from_env().sqlalchemy_url


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _MIGRATION_LOCK})
        context.run_migrations()


async def _run_online() -> None:
    engine = create_async_engine(_database_url(), hide_parameters=True, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline SQL generation isn't supported; run against a database.")
asyncio.run(_run_online())
