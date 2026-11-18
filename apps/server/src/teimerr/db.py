"""Database access: the engine, the runtime roles and scoped sessions.

Three roles touch the database (decision 0017):

- The login in `DATABASE_URL` owns the schema. Only `teimerr migrate` acts as it.
- `teimerr_app` does the work of one user. Row-level security limits it to rows
  whose `user_id` matches the transaction's `app.user_id`.
- `teimerr_system` does cross-user work: fan-out jobs, login lookup, invite
  redemption. Its policies match every row.

Every connection the server opens starts as `teimerr_app` with no user, so code
that skips the helpers below sees no rows and can't write any. The helpers set
the role, and the user for `teimerr_app`, at the start of every transaction a
session begins, and both end with that transaction, so nothing carries over to
the next user of a pooled connection. This module and the migrations are the
only places that switch roles or set `app.user_id` (test_db_scoping).
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, event, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import SessionTransaction

from teimerr.settings import Settings

APP_ROLE = "teimerr_app"
SYSTEM_ROLE = "teimerr_system"
USER_ID_SETTING = "app.user_id"


@dataclass(frozen=True, slots=True)
class _UserScope:
    user_id: UUID


@dataclass(frozen=True, slots=True)
class _SystemScope:
    pass


type _Scope = _UserScope | _SystemScope

_SCOPE_KEY = "teimerr.scope"


def create_db_engine(settings: Settings, **options: Any) -> AsyncEngine:
    """The runtime engine. Its connections start as teimerr_app, with no user."""
    url = settings.sqlalchemy_url
    return create_async_engine(
        url,
        # Keeps bound values (task titles, email addresses) out of exception
        # messages, and so out of logs and error reports.
        hide_parameters=True,
        pool_pre_ping=True,
        connect_args={"options": _with_app_role(url)},
        **options,
    )


def _with_app_role(url: URL) -> str:
    # libpq applies `-c` options in order, so ours wins over one in the URL.
    existing = url.query.get("options", "")
    if not isinstance(existing, str):
        existing = " ".join(existing)
    return f"{existing} -c role={APP_ROLE}".strip()


class Database:
    """The engine plus the only two ways to open a session."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def user_session(self, user_id: UUID) -> AsyncGenerator[AsyncSession]:
        """A session that sees and writes only this user's rows.

        Commits when the block ends and rolls back if it raises. A commit
        inside the block is allowed: the next transaction is scoped again.
        """
        async with self._open(_UserScope(user_id)) as session:
            yield session

    @asynccontextmanager
    async def system_session(self) -> AsyncGenerator[AsyncSession]:
        """A session that sees every user's rows. Only for cross-user work."""
        async with self._open(_SystemScope()) as session:
            yield session

    @asynccontextmanager
    async def _open(self, scope: _Scope) -> AsyncGenerator[AsyncSession]:
        async with self._sessions(info={_SCOPE_KEY: scope}) as session:
            event.listen(session.sync_session, "after_begin", _apply_scope)
            yield session
            await session.commit()

    async def ping(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def dispose(self) -> None:
        await self.engine.dispose()


def _apply_scope(session: Any, _transaction: SessionTransaction, connection: Connection) -> None:
    # Runs on every transaction the session begins, before its first statement.
    # SET LOCAL and set_config(..., true) both end with the transaction.
    scope: _Scope = session.info[_SCOPE_KEY]
    match scope:
        case _UserScope(user_id):
            connection.execute(text(f"SET LOCAL ROLE {APP_ROLE}"))
            connection.execute(
                text("SELECT set_config(:name, :user_id, true)"),
                {"name": USER_ID_SETTING, "user_id": str(user_id)},
            )
        case _SystemScope():
            connection.execute(text(f"SET LOCAL ROLE {SYSTEM_ROLE}"))
