"""Database access: the engine, the runtime roles and scoped sessions.

Four roles touch the database (decisions 0017 and 0023):

- The login in `DATABASE_URL` owns the schema. Only `teimerr migrate` acts as it.
- `teimerr_app` does the work of one user. Row-level security limits it to rows
  whose `user_id` matches the transaction's `app.user_id`.
- `teimerr_system` does cross-user work: fan-out jobs, login lookup, invite
  redemption, push token registration. Its policies match every row.
- `teimerr_queue` is Procrastinate's bookkeeping in the `procrastinate` schema:
  fetching jobs, worker heartbeats. It has no privileges on Teimerr's tables.

Every connection the server opens starts as `teimerr_app` with no user, so code
that skips the helpers below sees no rows and can't write any. The helpers set
the role, and the user for `teimerr_app`, at the start of every transaction a
session begins, and both end with that transaction, so nothing carries over to
the next user of a pooled connection. The job queue's own pool is the one
exception: its connections start as `teimerr_queue`. This module and the
migrations are the only places that choose a role or set `app.user_id`
(test_db_scoping).
"""

import asyncio
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Self, cast, override
from uuid import UUID

import psycopg
from sqlalchemy import Connection, CursorResult, Delete, Update, event, inspect, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,  # noqa: TID251 - every engine is made here
)
from sqlalchemy.orm import Session, SessionTransaction  # noqa: TID251 - see _ScopedSession
from sqlalchemy.pool import NullPool
from sqlalchemy.sql import ClauseElement

from teimerr.settings import Settings

# How long a cancelled connection attempt may take to finish, so it can be closed.
_FINISH_CANCELLED_CONNECT_SECONDS = 2

APP_ROLE = "teimerr_app"
SYSTEM_ROLE = "teimerr_system"
QUEUE_ROLE = "teimerr_queue"
USER_ID_SETTING = "app.user_id"
# Procrastinate's tables, functions and types (decision 0023). Its SQL names
# them without a schema, so connections that queue or run jobs search it too.
QUEUE_SCHEMA = "procrastinate"


@dataclass(frozen=True, slots=True)
class _UserScope:
    user_id: UUID


@dataclass(frozen=True, slots=True)
class _SystemScope:
    pass


type _Scope = _UserScope | _SystemScope

_SCOPE_KEY = "teimerr.scope"


class _ScopedSession(Session):
    """The sync half of each AsyncSession that Database opens; never used directly.

    async_sessionmaker takes the sync class, and the hook below is registered
    on it once instead of on every session.
    """


class AsyncConnection(psycopg.AsyncConnection[Any]):  # noqa: TID251 - the one subclass
    """psycopg's async connection, closed when its connection attempt is cancelled.

    psycopg 3.3 leaves the socket of a connection attempt cancelled during its
    handshake open until Python's cycle collector frees it, which may take
    long. Meanwhile Postgres keeps the backend waiting in `starting` for up to
    `authentication_timeout` (a minute by default): it counts against
    `max_connections`, and `DROP DATABASE … WITH (FORCE)` waits for it.
    Cancelled connects are ordinary: shutting down cancels the live updates'
    listener, and a request or job can be cancelled while its pool connects.

    So the attempt runs shielded from the caller's cancellation, and when the
    caller is cancelled, it is let finish (for two seconds at most) and
    closed. Every async connection the server opens is one of these
    (`create_db_engine`, `owner_engine`, `connect_listener`,
    `queue_pool_settings`) [ruff TID251].
    """

    @override
    @classmethod
    async def connect(cls, conninfo: str = "", **kwargs: Any) -> Self:
        attempt = asyncio.ensure_future(super().connect(conninfo, **kwargs))
        try:
            return await asyncio.shield(attempt)
        except asyncio.CancelledError:
            await _close_when_connected(attempt)
            raise


async def _close_when_connected[C: AsyncConnection](attempt: asyncio.Future[C]) -> None:
    try:
        async with asyncio.timeout(_FINISH_CANCELLED_CONNECT_SECONDS):
            connection = await asyncio.shield(attempt)
    except Exception:
        # It failed, so there is nothing to close; or the server is too slow to wait for.
        attempt.cancel()
        return
    except BaseException:
        # Cancelled again while waiting: give up on it too.
        attempt.cancel()
        raise
    await connection.close()


def create_db_engine(settings: Settings, **options: Any) -> AsyncEngine:
    """The runtime engine. Its connections start as teimerr_app, with no user.

    They search the queue's schema after `public`, so a session can queue a job
    in its own transaction (`teimerr.jobs`).
    """
    url = settings.sqlalchemy_url
    connect_args = {
        **options.pop("connect_args", {}),
        "options": _starting_as(url, APP_ROLE, f"public,{QUEUE_SCHEMA}"),
    }
    return _engine(url, connect_args, pool_pre_ping=True, **options)


def owner_engine(url: URL) -> AsyncEngine:
    """An engine for the login in DATABASE_URL itself, without the runtime's
    role: for the migrations, and for diagnosing a database they haven't set up."""
    return _engine(url, {}, poolclass=NullPool)


def _engine(url: URL, connect_args: dict[str, Any], **options: Any) -> AsyncEngine:
    conninfo = _libpq_url(url)

    async def connect() -> AsyncConnection:
        return await AsyncConnection.connect(conninfo, **connect_args)

    return create_async_engine(
        url,
        # Keeps bound values (task titles, email addresses) out of exception
        # messages, and so out of logs and error reports.
        hide_parameters=True,
        async_creator=connect,
        **options,
    )


def queue_pool_settings(settings: Settings) -> dict[str, Any]:
    """Arguments for the job queue's own pool, whose connections start as teimerr_queue.

    Procrastinate makes the pool from them, and its LISTEN connection too.
    Only `teimerr.jobs` uses them.
    """
    url = settings.sqlalchemy_url
    return {
        "conninfo": _libpq_url(url),
        "kwargs": {"options": _starting_as(url, QUEUE_ROLE, QUEUE_SCHEMA)},
        "connection_class": AsyncConnection,
    }


async def connect_listener(settings: Settings) -> AsyncConnection:
    """A connection of its own for LISTEN, as teimerr_app with no user.

    It needs a direct connection to Postgres: a pooler in transaction mode
    (PgBouncer's default) drops LISTEN between transactions.
    """
    url = settings.sqlalchemy_url
    return await AsyncConnection.connect(
        _libpq_url(url), autocommit=True, options=_starting_as(url, APP_ROLE, "public")
    )


def _libpq_url(url: URL) -> str:
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def _starting_as(url: URL, role: str, search_path: str) -> str:
    # Passing `options` makes libpq ignore PGOPTIONS, so carry it over as libpq
    # would: the URL's options win over the environment's. libpq applies `-c`
    # options in order, so the role and search path added last win over ones
    # set earlier.
    existing = url.query.get("options") or os.environ.get("PGOPTIONS", "")
    if not isinstance(existing, str):
        existing = " ".join(existing)
    return f"{existing} -c role={role} -c search_path={search_path}".strip()


class Database:
    """The engine plus the only two ways to open a session."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self._sessions = async_sessionmaker(
            engine, expire_on_commit=False, sync_session_class=_ScopedSession
        )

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
            yield session
            await session.commit()

    async def ping(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def roles_missing(self) -> bool:
        """Whether Postgres answers but has no teimerr_app role: `migrate` never ran.

        Connects without the role, which every runtime connection would need.
        For diagnosing a failed ping only.
        """
        engine = owner_engine(self.engine.url)
        try:
            async with engine.connect() as connection:
                found = await connection.scalar(
                    text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": APP_ROLE}
                )
        finally:
            await engine.dispose()
        return found is None

    async def dispose(self) -> None:
        await self.engine.dispose()


def session_user(session: AsyncSession) -> UUID | None:
    """The user a session is scoped to, or None for a system session."""
    match session.info.get(_SCOPE_KEY):
        case _UserScope(user_id):
            return user_id
        case _SystemScope():
            return None
        case _:
            raise RuntimeError("Open sessions with Database.user_session() or system_session().")


async def rows_affected(session: AsyncSession, statement: Delete | Update) -> int:
    """Run an UPDATE or DELETE; how many rows it changed, without fetching them."""
    result = await session.execute(statement)
    # SQLAlchemy returns a CursorResult for DML, but types it as Result.
    return cast(CursorResult[Any], result).rowcount


async def driver_connection(session: AsyncSession) -> AsyncConnection:
    """The psycopg connection under a session, in the session's transaction.

    For libraries that take a psycopg connection, such as Procrastinate when it
    queues a job: what they run commits or rolls back with the session.
    """
    connection = await session.connection()
    raw = await connection.get_raw_connection()
    driver = raw.driver_connection
    if not isinstance(driver, AsyncConnection):
        raise TypeError(f"Expected a Teimerr AsyncConnection, got {type(driver).__name__}")
    return driver


@event.listens_for(_ScopedSession, "before_flush")
def _python_values_only(session: Session, _context: object, _instances: object) -> None:
    # A SQL expression on an ORM attribute (`row.expires_at = func.now() + …`)
    # leaves it unloaded after the write, and reading it later needs I/O that a
    # closed or async session can't do. Use update().values() for SQL-side values.
    for row in (*session.new, *session.dirty):
        for name, value in inspect(row).dict.items():
            if isinstance(value, ClauseElement):
                raise TypeError(
                    f"{type(row).__name__}.{name} is a SQL expression. Assign a Python value "
                    "(e.g. datetime.now(UTC) + …), or write it with update().values()."
                )


@event.listens_for(_ScopedSession, "after_begin")
def _apply_scope(
    session: Session, _transaction: SessionTransaction, connection: Connection
) -> None:
    # Runs on every transaction the session begins, before its first statement,
    # in one round trip. set_config(…, true) ends with the transaction.
    scope = session.info.get(_SCOPE_KEY)
    match scope:
        case _UserScope(user_id):
            connection.execute(
                text("SELECT set_config('role', :role, true), set_config(:name, :user_id, true)"),
                {"role": APP_ROLE, "name": USER_ID_SETTING, "user_id": str(user_id)},
            )
        case _SystemScope():
            connection.execute(
                text("SELECT set_config('role', :role, true)"), {"role": SYSTEM_ROLE}
            )
        case _:
            raise RuntimeError("Open sessions with Database.user_session() or system_session().")
