"""Sessions, rate limits and setup codes, below the HTTP layer."""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import anyio
import pytest
from sqlalchemy import func, select, text, update

from support import identity, make_settings
from teimerr.db.database import Database, create_db_engine
from teimerr.db.models import DeviceSession, Invite, User
from teimerr.services import rate_limits, sessions, setup
from teimerr.services.keys import InstanceKeys
from teimerr.services.login_providers import ProviderConfig
from teimerr.services.rate_limits import Limit

pytestmark = [pytest.mark.anyio, pytest.mark.db]


async def _session(database: Database, user_id: uuid.UUID) -> tuple[uuid.UUID, str]:
    session_id, refresh_token = uuid.uuid7(), f"refresh-{uuid.uuid4().hex}"
    async with database.system_session() as db:
        await sessions.create_session(
            db,
            session_id=session_id,
            user_id=user_id,
            client="ios",
            device_name=None,
            refresh_token=refresh_token,
        )
    return session_id, refresh_token


async def test_an_expired_session_cannot_refresh(database: Database, alice: uuid.UUID) -> None:
    session_id, refresh_token = await _session(database, alice)
    async with database.system_session() as db:
        await db.execute(
            update(DeviceSession)
            .where(DeviceSession.id == session_id)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )

    async with database.system_session() as db:
        assert await sessions.use_refresh_token(db, refresh_token) is None


async def test_refreshing_keeps_the_session_alive(database: Database, alice: uuid.UUID) -> None:
    session_id, refresh_token = await _session(database, alice)

    async with database.system_session() as db:
        grant = await sessions.use_refresh_token(db, refresh_token)
        assert grant is not None
        await sessions.rotate_refresh_token(db, grant, "the-next-token")
    async with database.system_session() as db:
        session = await db.get_one(DeviceSession, session_id)

    assert session.expires_at > datetime.now(UTC) + sessions.SESSION_IDLE - timedelta(minutes=1)
    async with database.system_session() as db:
        assert await sessions.use_refresh_token(db, "the-next-token") is not None


async def test_a_user_lists_only_their_active_sessions(
    database: Database, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    kept, _ = await _session(database, alice)
    revoked, _ = await _session(database, alice)
    await _session(database, bob)
    async with database.user_session(alice) as db:
        assert await sessions.revoke_session(db, revoked)

    async with database.user_session(alice) as db:
        listed = [session.id for session in await sessions.list_sessions(db)]

    assert listed == [kept]


async def test_rate_limits_count_per_address_and_window(database: Database) -> None:
    keys = InstanceKeys.from_settings(make_settings("postgresql://unused/db"))
    limit = Limit(f"test-{uuid.uuid4().hex}", hits=2, window=timedelta(minutes=10))

    async with database.system_session() as db:
        answers = [await rate_limits.hit(db, keys, limit, "10.0.0.1") for _ in range(3)]
        elsewhere = await rate_limits.hit(db, keys, limit, "10.0.0.2")

    assert answers[:2] == [None, None]
    assert answers[2] is not None
    assert 1 <= answers[2] <= 600
    assert elsewhere is None


def test_setup_codes_are_readable_and_forgiving() -> None:
    code = setup.new_code()

    groups = code.split("-")
    assert [len(group) for group in groups] == [5, 5, 5, 5]
    assert setup.normalize(f" {code.lower()} ") == code.replace("-", "")
    assert setup.normalize("oil-u") == "011V"


async def test_orm_rows_take_python_values_only(database: Database, alice: uuid.UUID) -> None:
    with pytest.raises(TypeError, match=r"Invite\.expires_at is a SQL expression"):
        async with database.system_session() as db:
            db.add(Invite(created_by=alice, code_hash=uuid.uuid4().bytes, expires_at=func.now()))

    async with database.system_session() as db:
        assert (await db.scalars(select(Invite).where(Invite.created_by == alice))).all() == []


async def _waiting_for_a_lock(database: Database) -> bool:
    async with database.engine.connect() as connection:
        waiting = await connection.scalar(
            text("SELECT count(*) FROM pg_locks WHERE NOT granted AND locktype = 'transactionid'")
        )
    return bool(waiting)


async def test_two_refreshes_with_one_token_cannot_both_win(
    database: Database, alice: uuid.UUID
) -> None:
    _, refresh_token = await _session(database, alice)

    async def second_refresh() -> sessions.RefreshGrant | None:
        async with database.system_session() as db:
            return await sessions.use_refresh_token(db, refresh_token)

    async with database.system_session() as first:
        grant = await sessions.use_refresh_token(first, refresh_token)
        assert grant is not None
        second = asyncio.create_task(second_refresh())
        with anyio.fail_after(5):
            # Polls Postgres, which can't set an Event when the lock wait starts.
            while not await _waiting_for_a_lock(database):  # noqa: ASYNC110
                await anyio.sleep(0.01)
        await sessions.rotate_refresh_token(first, grant, f"next-{uuid.uuid4().hex}")

    assert await second is None


@pytest.fixture
async def fresh_database(fresh_url: str) -> AsyncGenerator[Database]:
    database = Database(create_db_engine(make_settings(fresh_url)))
    try:
        yield database
    finally:
        await database.dispose()


async def test_two_setups_at_once_make_one_first_admin(fresh_database: Database) -> None:
    keys = InstanceKeys.from_settings(make_settings("postgresql://unused/db"))
    config = ProviderConfig("google", "client-id", "client-secret")
    async with fresh_database.system_session() as db:
        codes = [await setup.issue(db, "start") for _ in range(2)]
        grants = [await setup.check(db, issued.code) for issued in codes]

    async def finish(index: int) -> setup.SetupResult | None:
        grant = grants[index]
        assert grant is not None
        async with fresh_database.system_session() as db:
            return await setup.complete(db, keys, grant.code_id, config, identity(f"admin-{index}"))

    results = await asyncio.gather(finish(0), finish(1))

    assert sorted(result is None for result in results) == [False, True]
    async with fresh_database.system_session() as db:
        roles = (await db.scalars(select(User.role))).all()
    assert roles == ["admin"]
