"""Live updates: telling a user's open apps what changed, from any process.

A service that changes a user's data calls `notify_user` in the same
transaction. That sends a Postgres NOTIFY, which Postgres delivers when the
transaction commits and drops if it rolls back. Each web process listens on
one connection (`listen`) and forwards each change to that user's open event
streams (`teimerr.web.live`), so the apps know what to refetch.

Messages carry IDs only; the apps fetch the rest through the API. Two
messages close streams instead: a session that ended, and a deleted account.

A NOTIFY sent while a process isn't listening is lost to it. That is why a
process closes all its streams when its connection drops: the apps reconnect
and refetch.
"""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing, asynccontextmanager
from datetime import timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

import psycopg
import structlog
from psycopg import sql
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.database import connect_listener
from teimerr.settings import Settings

CHANNEL = "teimerr_live_updates"
# A listening connection that heard nothing for this long is asked to answer,
# so one that dropped silently is noticed instead of leaving streams quiet.
_CHECK_AFTER = timedelta(seconds=30)
_CHECK_TIMEOUT = timedelta(seconds=5)

type Resource = Literal["task", "session"]

log = structlog.stdlib.get_logger(__name__)


class _Message(BaseModel):
    model_config = ConfigDict(frozen=True)


class Changed(_Message):
    """Something of the user's changed: the app refetches what shows this resource."""

    kind: Literal["changed"] = "changed"
    user_id: UUID
    resource: Resource
    id: UUID


class SessionEnded(_Message):
    """A session was revoked: its streams close, and its user's other devices hear of it."""

    kind: Literal["session_ended"] = "session_ended"
    user_id: UUID
    session_id: UUID


class AccountDeleted(_Message):
    """The account is gone: all its streams close."""

    kind: Literal["account_deleted"] = "account_deleted"
    user_id: UUID


type Message = Changed | SessionEnded | AccountDeleted

_MESSAGE: TypeAdapter[Message] = TypeAdapter(
    Annotated[Changed | SessionEnded | AccountDeleted, Field(discriminator="kind")]
)


async def notify_user(db: AsyncSession, user_id: UUID, resource: Resource, id: UUID) -> None:  # noqa: A002
    """Tell the user's open apps that `resource` `id` changed, once `db` commits."""
    await _send(db, Changed(user_id=user_id, resource=resource, id=id))


async def notify_session_ended(db: AsyncSession, user_id: UUID, session_id: UUID) -> None:
    await _send(db, SessionEnded(user_id=user_id, session_id=session_id))


async def notify_account_deleted(db: AsyncSession, user_id: UUID) -> None:
    await _send(db, AccountDeleted(user_id=user_id))


async def _send(db: AsyncSession, message: Message) -> None:
    await db.execute(select(func.pg_notify(CHANNEL, message.model_dump_json())))


def parse(payload: str) -> Message | None:
    """A message from a NOTIFY payload, or None for one this version doesn't know."""
    try:
        return _MESSAGE.validate_json(payload)
    except ValidationError:
        # A newer server, mid-deploy, may send kinds this one doesn't know yet.
        log.warning("live_update_unreadable")
        return None


@asynccontextmanager
async def listen(settings: Settings) -> AsyncGenerator[AsyncIterator[Message]]:
    """Listen on a connection of its own.

    Entering returns once Postgres is listening, so every change committed
    after that arrives. Iterating yields the messages until the connection
    drops, which raises `psycopg.OperationalError` or `TimeoutError`.
    """
    connection = await connect_listener(settings)
    try:
        await connection.execute(sql.SQL("LISTEN {}").format(sql.Identifier(CHANNEL)))
        # While it waits, psycopg's notifies() holds the connection's lock,
        # which closing the connection needs too: close the messages first.
        async with aclosing(_messages(connection)) as messages:
            yield messages
    finally:
        await connection.close()


async def _messages(connection: psycopg.AsyncConnection[Any]) -> AsyncGenerator[Message]:
    while True:
        notifies = connection.notifies(timeout=_CHECK_AFTER.total_seconds())
        async with aclosing(notifies):
            async for notify in notifies:
                message = parse(notify.payload)
                if message is not None:
                    yield message
        async with asyncio.timeout(_CHECK_TIMEOUT.total_seconds()):
            await connection.execute("SELECT 1")
