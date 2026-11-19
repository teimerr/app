"""Housekeeping deletes what has expired or ended, and keeps everything else."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from factories import device_session, new_user
from teimerr.db.database import Database
from teimerr.db.models import DeviceSession, Invite, OAuthCode, RateLimit, SetupCode
from teimerr.services import housekeeping
from teimerr.services.housekeeping import Deleted

pytestmark = [pytest.mark.anyio, pytest.mark.db]

_NOW = datetime.now(UTC)
_PAST = _NOW - timedelta(minutes=1)
_FUTURE = _NOW + timedelta(days=1)


def _code(user_id: UUID, expires_at: datetime) -> OAuthCode:
    return OAuthCode(
        user_id=user_id,
        code_hash=uuid4().bytes,
        client_id="teimerr-ios",
        redirect_uri="teimerr://auth",
        code_challenge="x" * 43,
        code_challenge_method="S256",
        expires_at=expires_at,
    )


def _setup_code(expires_at: datetime, *, used: bool = False) -> SetupCode:
    return SetupCode(
        code_hash=uuid4().bytes,
        purpose="cli",
        expires_at=expires_at,
        used_at=_PAST if used else None,
    )


def _invite(admin: UUID, expires_at: datetime, used_by: UUID | None = None) -> Invite:
    return Invite(
        created_by=admin,
        code_hash=uuid4().bytes,
        expires_at=expires_at,
        used_by=used_by,
        used_at=_PAST if used_by else None,
    )


def _session(user_id: UUID, *, expires_at: datetime, revoked: bool = False) -> DeviceSession:
    session = device_session(user_id)
    session.expires_at = expires_at
    session.revoked_at = _PAST if revoked else None
    return session


async def test_expired_and_ended_rows_go_and_the_rest_stay(fresh_database: Database) -> None:
    admin, member = await new_user(fresh_database, "admin"), await new_user(fresh_database)
    kept_session = _session(member, expires_at=_FUTURE)
    async with fresh_database.system_session() as db:
        db.add_all(
            [
                _code(member, _PAST),
                _code(member, _FUTURE),
                _setup_code(_PAST),
                _setup_code(_FUTURE, used=True),
                _setup_code(_FUTURE),
                _invite(admin, _PAST),
                _invite(admin, _PAST, used_by=member),
                _invite(admin, _FUTURE),
                _session(member, expires_at=_PAST),
                _session(member, expires_at=_FUTURE, revoked=True),
                kept_session,
                RateLimit(bucket=b"old", window_start=_NOW - timedelta(hours=2), hits=1),
                RateLimit(bucket=b"current", window_start=_NOW, hits=1),
            ]
        )

    async with fresh_database.system_session() as db:
        deleted = await housekeeping.delete_expired(db)
    async with fresh_database.system_session() as db:
        sessions = list(await db.scalars(select(DeviceSession.id)))
        invites = list(await db.scalars(select(Invite.expires_at > _NOW)))
        buckets = list(await db.scalars(select(RateLimit.bucket)))

    assert deleted == Deleted(
        oauth_codes=1, setup_codes=2, invites=1, device_sessions=2, rate_limits=1
    )
    assert sessions == [kept_session.id]
    # The used invite stays, though it expired: it says who invited whom.
    assert sorted(invites) == [False, True]
    assert buckets == [b"current"]
