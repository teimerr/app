"""Database engine. Sessions, roles and row-level security arrive with 0.3."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from teimerr.settings import Settings


def create_db_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.sqlalchemy_url,
        # Keeps bound values (task titles, email addresses) out of exception
        # messages, and so out of logs and error reports.
        hide_parameters=True,
        pool_pre_ping=True,
    )


async def ping(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
