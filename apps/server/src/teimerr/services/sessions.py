"""Device sessions and their rotating refresh tokens (decision 0021).

A session is one signed-in device. Each refresh hands out a new refresh token
and marks the old one used. A used token that comes back means two parties
hold the session's tokens: one of them stole it. The server can't tell which,
so it revokes the session (RFC 9700 §4.14.2). The one exception is a token
used moments ago, which is two requests of the same client racing; that
request is refused without revoking anything.

The login flow (teimerr_system) creates and rotates sessions; a user may list
and revoke their own (teimerr_app). A session's event streams last as long as
the session (decision 0024), so creating and revoking one tells the user's
open apps (`teimerr.services.live_updates`).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import ColumnElement, and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.database import rows_affected
from teimerr.db.models import Client, DeviceSession, RefreshToken
from teimerr.services import live_updates
from teimerr.services.tokens import hash_secret

# A session that isn't refreshed for this long ends.
SESSION_IDLE = timedelta(days=90)
# Two refreshes this close together are one client racing itself.
REUSE_GRACE = timedelta(seconds=10)
# Used tokens are kept as long as a quiet device could still come back with
# one: a device that hasn't refreshed for this long has a dead session anyway.
USED_TOKEN_RETENTION = SESSION_IDLE

log = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RefreshGrant:
    """A current refresh token, with its session locked until the transaction ends."""

    token_id: UUID
    session_id: UUID
    user_id: UUID
    client: Client


@dataclass(frozen=True, slots=True)
class SessionInfo:
    id: UUID
    client: Client
    device_name: str | None
    created_at: datetime
    last_used_at: datetime


def _active() -> list[ColumnElement[bool]]:
    return [DeviceSession.revoked_at.is_(None), DeviceSession.expires_at > func.now()]


async def create_session(
    db: AsyncSession,
    *,
    session_id: UUID,
    user_id: UUID,
    client: Client,
    device_name: str | None,
    refresh_token: str,
) -> None:
    db.add(
        DeviceSession(
            id=session_id,
            user_id=user_id,
            client=client,
            device_name=device_name,
            expires_at=datetime.now(UTC) + SESSION_IDLE,
        )
    )
    await db.flush()
    db.add(
        RefreshToken(user_id=user_id, session_id=session_id, token_hash=hash_secret(refresh_token))
    )
    await db.flush()
    await live_updates.notify_user(db, user_id, "session", session_id)
    log.info("session_created", session_id=session_id, user_id=user_id, client=client)


async def use_refresh_token(db: AsyncSession, refresh_token: str) -> RefreshGrant | None:
    """The current token's grant, or None. A used token coming back revokes its session."""
    recently = RefreshToken.used_at > func.now() - REUSE_GRACE
    row = (
        await db.execute(
            select(RefreshToken, DeviceSession, recently.label("used_recently"))
            .join(
                DeviceSession,
                and_(
                    DeviceSession.id == RefreshToken.session_id,
                    DeviceSession.user_id == RefreshToken.user_id,
                ),
            )
            .where(RefreshToken.token_hash == hash_secret(refresh_token), *_active())
            # Concurrent refreshes of one session take turns. Both rows are locked:
            # after waiting, Postgres re-reads only locked rows, and the token's
            # used_at is what tells the second refresh it lost.
            .with_for_update(of=(DeviceSession, RefreshToken))
        )
    ).one_or_none()
    if row is None:
        return None
    token, session, used_recently = row
    if token.used_at is None:
        return RefreshGrant(
            token_id=token.id, session_id=session.id, user_id=session.user_id, client=session.client
        )
    if used_recently:
        log.info("refresh_token_raced", session_id=session.id)
    else:
        log.warning("refresh_token_reused", session_id=session.id, user_id=session.user_id)
        await revoke_session(db, session.id)
    return None


async def rotate_refresh_token(db: AsyncSession, grant: RefreshGrant, refresh_token: str) -> None:
    """Replace the grant's token with a new one and keep the session alive."""
    await db.execute(
        update(RefreshToken).where(RefreshToken.id == grant.token_id).values(used_at=func.now())
    )
    db.add(
        RefreshToken(
            user_id=grant.user_id,
            session_id=grant.session_id,
            token_hash=hash_secret(refresh_token),
        )
    )
    await db.execute(
        update(DeviceSession)
        .where(DeviceSession.id == grant.session_id)
        .values(last_used_at=func.now(), expires_at=func.now() + SESSION_IDLE)
    )
    await db.execute(
        delete(RefreshToken).where(
            RefreshToken.session_id == grant.session_id,
            RefreshToken.used_at < func.now() - USED_TOKEN_RETENTION,
        )
    )
    await db.flush()


async def session_of_refresh_token(db: AsyncSession, refresh_token: str) -> RefreshGrant | None:
    """The active session a refresh token belongs to, current or used. For revocation."""
    row = (
        await db.execute(
            select(RefreshToken.id, DeviceSession.id, DeviceSession.user_id, DeviceSession.client)
            .join(DeviceSession, DeviceSession.id == RefreshToken.session_id)
            .where(RefreshToken.token_hash == hash_secret(refresh_token), *_active())
        )
    ).one_or_none()
    if row is None:
        return None
    token_id, session_id, user_id, client = row
    return RefreshGrant(token_id=token_id, session_id=session_id, user_id=user_id, client=client)


async def session_client(db: AsyncSession, session_id: UUID) -> Client | None:
    """The client of an active session. For revocation by access token."""
    return await db.scalar(
        select(DeviceSession.client).where(DeviceSession.id == session_id, *_active())
    )


async def revoke_session(db: AsyncSession, session_id: UUID) -> bool:
    """Revoke a session and close its event streams.

    Works as either role; teimerr_app reaches only its own.
    """
    user_id = await db.scalar(
        update(DeviceSession)
        .where(DeviceSession.id == session_id, DeviceSession.revoked_at.is_(None))
        .values(revoked_at=func.now())
        .returning(DeviceSession.user_id)
    )
    if user_id is None:
        return False
    await live_updates.notify_session_ended(db, user_id, session_id)
    log.info("session_revoked", session_id=session_id)
    return True


async def is_active(db: AsyncSession, session_id: UUID) -> bool:
    return await time_left(db, session_id) is not None


async def time_left(db: AsyncSession, session_id: UUID) -> timedelta | None:
    """How long an active session lasts unless refreshed; None if it isn't active.

    Measured by the database's clock, which decides expiry, so a web
    process whose clock differs still waits the right time.
    """
    return await db.scalar(
        select(DeviceSession.expires_at - func.now()).where(
            DeviceSession.id == session_id, *_active()
        )
    )


async def delete_ended(db: AsyncSession) -> int:
    """Revoked and expired sessions, with their tokens. teimerr_system only; for housekeeping.

    Their streams are closed already: at revocation, or by the stream itself at expiry.
    """
    return await rows_affected(
        db,
        delete(DeviceSession).where(
            or_(DeviceSession.revoked_at.is_not(None), DeviceSession.expires_at <= func.now())
        ),
    )


async def list_sessions(db: AsyncSession) -> list[SessionInfo]:
    """The active sessions the transaction's user can see, newest first."""
    rows = await db.scalars(
        select(DeviceSession).where(*_active()).order_by(DeviceSession.id.desc())
    )
    return [
        SessionInfo(
            id=row.id,
            client=row.client,
            device_name=row.device_name,
            created_at=row.created_at,
            last_used_at=row.last_used_at,
        )
        for row in rows
    ]
