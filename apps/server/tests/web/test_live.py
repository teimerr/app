"""The web process's hub: one LISTEN connection, fanned out to open streams."""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta

import psycopg
import pytest

from support import eventually
from teimerr.db.database import Database
from teimerr.services import accounts, live_updates, sessions
from teimerr.services.live_updates import Changed
from teimerr.settings import Settings
from teimerr.web import live
from teimerr.web.live import LiveHub, Stream

pytestmark = [pytest.mark.anyio, pytest.mark.db]


@pytest.fixture
async def hub(settings: Settings) -> AsyncGenerator[LiveHub]:
    hub = LiveHub(settings)
    listener = asyncio.create_task(hub.run())
    try:
        await eventually(lambda: hub.listening)
        yield hub
    finally:
        listener.cancel()
        with pytest.raises(asyncio.CancelledError):
            await listener


async def _open(hub: LiveHub, user_id: uuid.UUID) -> Stream:
    stream = await hub.open(user_id, uuid.uuid7())
    assert stream is not None
    return stream


async def _next(stream: Stream) -> Changed | None:
    async with asyncio.timeout(5):
        return await stream.next()


async def _notify(database: Database, user_id: uuid.UUID, task_id: uuid.UUID) -> None:
    async with database.user_session(user_id) as db:
        await live_updates.notify_user(db, user_id, "task", task_id)


async def test_a_change_reaches_every_stream_of_its_user_and_no_other(
    hub: LiveHub, database: Database, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    phone, laptop, bobs = await _open(hub, alice), await _open(hub, alice), await _open(hub, bob)
    task_id, bobs_task = uuid.uuid7(), uuid.uuid7()

    await _notify(database, alice, task_id)
    await _notify(database, bob, bobs_task)

    expected = Changed(user_id=alice, resource="task", id=task_id)
    assert (await _next(phone), await _next(laptop)) == (expected, expected)
    assert await _next(bobs) == Changed(user_id=bob, resource="task", id=bobs_task)


async def test_a_revoked_session_loses_its_stream_and_the_users_others_hear_of_it(
    hub: LiveHub, database: Database, alice: uuid.UUID
) -> None:
    session_id = uuid.uuid7()
    async with database.system_session() as db:
        await sessions.create_session(
            db,
            session_id=session_id,
            user_id=alice,
            client="ios",
            device_name=None,
            refresh_token=f"refresh-{uuid.uuid4().hex}",
        )
    revoked = await hub.open(alice, session_id)
    other = await _open(hub, alice)
    assert revoked is not None

    async with database.user_session(alice) as db:
        await sessions.revoke_session(db, session_id)

    assert await _next(revoked) is None
    assert await _next(other) == Changed(user_id=alice, resource="session", id=session_id)


async def test_a_deleted_account_loses_all_its_streams(
    hub: LiveHub, database: Database, bob: uuid.UUID
) -> None:
    streams = [await _open(hub, bob) for _ in range(2)]

    async with database.user_session(bob) as db:
        await accounts.delete_account(db, bob)

    assert [await _next(stream) for stream in streams] == [None, None]


async def test_losing_the_connection_closes_every_stream_until_it_is_back(
    hub: LiveHub, database: Database, migrated_database_url: str, alice: uuid.UUID
) -> None:
    before = await _open(hub, alice)

    with psycopg.connect(migrated_database_url, autocommit=True) as admin:
        admin.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND query LIKE 'LISTEN %%'"
        )

    assert await _next(before) is None
    await eventually(lambda: hub.listening)
    after = await _open(hub, alice)
    task_id = uuid.uuid7()
    await _notify(database, alice, task_id)
    assert await _next(after) == Changed(user_id=alice, resource="task", id=task_id)


async def test_no_stream_opens_while_the_hub_cannot_listen(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "_WAIT_FOR_LISTENING", timedelta(milliseconds=50))
    hub = LiveHub(settings)  # never started

    assert await hub.open(uuid.uuid7(), uuid.uuid7()) is None


async def test_a_stream_that_falls_far_behind_is_closed() -> None:
    user_id = uuid.uuid7()
    stream = Stream(user_id, uuid.uuid7())

    for _ in range(live.MAX_PENDING + 1):
        stream.push(Changed(user_id=user_id, resource="task", id=uuid.uuid7()))

    assert stream.closed
    assert await _next(stream) is None


async def test_an_unexpected_error_does_not_end_live_updates(
    hub: LiveHub, database: Database, alice: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = await _open(hub, alice)
    dispatch = LiveHub._dispatch  # pyright: ignore[reportPrivateUsage]
    broken: list[object] = []

    def dispatch_with_a_bug(self: LiveHub, message: live_updates.Message) -> None:
        if not broken:
            broken.append(message)
            raise RuntimeError("a bug")
        dispatch(self, message)

    monkeypatch.setattr(LiveHub, "_dispatch", dispatch_with_a_bug)
    await _notify(database, alice, uuid.uuid7())

    assert await _next(before) is None
    await eventually(lambda: hub.listening)
    after = await _open(hub, alice)
    task_id = uuid.uuid7()
    await _notify(database, alice, task_id)
    assert await _next(after) == Changed(user_id=alice, resource="task", id=task_id)


async def test_stopping_ends_every_stream_and_opens_no_more(hub: LiveHub, alice: uuid.UUID) -> None:
    stream = await _open(hub, alice)

    hub.stop()

    assert await _next(stream) is None
    assert await hub.open(alice, uuid.uuid7()) is None
