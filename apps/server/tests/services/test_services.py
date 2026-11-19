"""Sessions, rate limits and setup codes, below the HTTP layer."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from support import make_settings
from teimerr.db.database import Database
from teimerr.db.models import DeviceSession, Invite
from teimerr.services import rate_limits, sessions, setup
from teimerr.services.keys import InstanceKeys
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
