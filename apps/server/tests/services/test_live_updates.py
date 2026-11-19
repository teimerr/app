"""Live updates below HTTP: NOTIFY on commit, LISTEN on a connection of its own."""

import asyncio
import uuid
from collections.abc import AsyncIterator

import psycopg
import pytest
from sqlalchemy import func, select

from factories import new_user
from teimerr.db.database import Database
from teimerr.services import accounts, live_updates, sessions
from teimerr.services.live_updates import (
    CHANNEL,
    AccountDeleted,
    Changed,
    Message,
    SessionEnded,
)
from teimerr.settings import Settings

pytestmark = [pytest.mark.anyio, pytest.mark.db]


async def _next(messages: AsyncIterator[Message]) -> Message:
    async with asyncio.timeout(5):
        return await anext(messages)


async def test_a_change_arrives_once_its_transaction_commits(
    settings: Settings, database: Database, alice: uuid.UUID
) -> None:
    rolled_back, committed = uuid.uuid7(), uuid.uuid7()

    async def notify_then_fail() -> None:
        async with database.user_session(alice) as db:
            await live_updates.notify_user(db, alice, "task", rolled_back)
            raise RuntimeError("rolled back")

    async with live_updates.listen(settings) as messages:
        with pytest.raises(RuntimeError):
            await notify_then_fail()
        async with database.user_session(alice) as db:
            await live_updates.notify_user(db, alice, "task", committed)

        assert await _next(messages) == Changed(user_id=alice, resource="task", id=committed)


async def test_sessions_and_accounts_announce_their_changes(
    settings: Settings, database: Database
) -> None:
    user_id = await new_user(database)
    session_id = uuid.uuid7()

    async with live_updates.listen(settings) as messages:
        async with database.system_session() as db:
            await sessions.create_session(
                db,
                session_id=session_id,
                user_id=user_id,
                client="ios",
                device_name=None,
                refresh_token=f"refresh-{uuid.uuid4().hex}",
            )
        async with database.user_session(user_id) as db:
            await sessions.revoke_session(db, session_id)
        async with database.user_session(user_id) as db:
            await accounts.delete_account(db, user_id)

        assert [await _next(messages) for _ in range(3)] == [
            Changed(user_id=user_id, resource="session", id=session_id),
            SessionEnded(user_id=user_id, session_id=session_id),
            AccountDeleted(user_id=user_id),
        ]


async def test_revoking_a_revoked_session_announces_nothing(
    settings: Settings, database: Database, alice: uuid.UUID
) -> None:
    async with live_updates.listen(settings) as messages:
        async with database.user_session(alice) as db:
            assert not await sessions.revoke_session(db, uuid.uuid7())
            await live_updates.notify_user(db, alice, "task", alice)

        assert isinstance(await _next(messages), Changed)


async def test_messages_this_version_cannot_read_are_skipped(
    settings: Settings, database: Database, alice: uuid.UUID
) -> None:
    async with live_updates.listen(settings) as messages:
        async with database.system_session() as db:
            await db.execute(select(func.pg_notify(CHANNEL, '{"kind": "from_the_future"}')))
            await live_updates.notify_user(db, alice, "task", alice)

        assert await _next(messages) == Changed(user_id=alice, resource="task", id=alice)


async def test_a_dropped_connection_ends_the_messages(
    settings: Settings, migrated_database_url: str
) -> None:
    async with live_updates.listen(settings) as messages:
        with psycopg.connect(migrated_database_url, autocommit=True) as admin:
            terminated = admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = current_database() AND query LIKE 'LISTEN %%'"
            ).fetchall()
        assert terminated == [(True,)]

        with pytest.raises(psycopg.OperationalError):
            await _next(messages)
