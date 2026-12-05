"""Invite links, which let a new person sign up on an invite-only instance (decision 0005).

Admins create, list and revoke invites as themselves (teimerr_app, admin-only
by policy). Redemption happens during sign-up, as teimerr_system, in
`teimerr.services.accounts`.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import delete, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.database import rows_affected
from teimerr.db.models import Invite, User
from teimerr.services.tokens import hash_secret, new_secret

INVITE_LIFETIME = timedelta(days=7)
_INVITE_LOCK_SEED = 0x7465_696D_494E_5654  # "teimINVT"

log = structlog.stdlib.get_logger(__name__)


class EmailAlreadyInvitedError(Exception):
    """A pending or accepted invitation already exists for this email."""


class OwnEmailError(Exception):
    """The admin made the invite out to their own account's email address."""


@dataclass(frozen=True, slots=True)
class InviteInfo:
    id: UUID
    email: str | None
    created_by: UUID
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None


def _info(invite: Invite) -> InviteInfo:
    return InviteInfo(
        id=invite.id,
        email=invite.email,
        created_by=invite.created_by,
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        used_at=invite.used_at,
    )


async def create_invite(
    db: AsyncSession, *, created_by: UUID, email: str | None
) -> tuple[InviteInfo, str]:
    """A new invite and its code, which is shown once and stored only as a hash."""
    if email is not None:
        await _require_someone_else(db, created_by, email)
        await _require_uninvited(db, email)
    code = new_secret()
    invite = Invite(
        created_by=created_by,
        email=email,
        code_hash=hash_secret(code),
        expires_at=datetime.now(UTC) + INVITE_LIFETIME,
    )
    db.add(invite)
    await db.flush()
    log.info("invite_created", invite_id=invite.id)
    return _info(invite), code


async def _require_someone_else(db: AsyncSession, created_by: UUID, email: str) -> None:
    # Case-folded as on redemption, which compares the login's email the same way.
    own = await db.scalar(select(User.email).where(User.id == created_by))
    if own is not None and own.casefold() == email.casefold():
        raise OwnEmailError


async def _require_uninvited(db: AsyncSession, email: str) -> None:
    # Use Unicode case folding as on redemption. Serialize concurrent creates
    # for this address, then read the invites with a fresh transaction snapshot.
    address = func.casefold(literal(email).collate("pg_unicode_fast"))
    await db.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(address, _INVITE_LOCK_SEED)))
    )
    existing = await db.scalar(
        select(Invite.id)
        .where(
            func.casefold(Invite.email.collate("pg_unicode_fast")) == address,
            or_(Invite.used_at.is_not(None), Invite.expires_at > func.now()),
        )
        .limit(1)
    )
    if existing is not None:
        raise EmailAlreadyInvitedError


async def list_invites(db: AsyncSession) -> list[InviteInfo]:
    rows = await db.scalars(select(Invite).order_by(Invite.id.desc()))
    return [_info(row) for row in rows]


async def revoke_invite(db: AsyncSession, invite_id: UUID) -> bool:
    deleted = await db.execute(delete(Invite).where(Invite.id == invite_id).returning(Invite.id))
    found = deleted.one_or_none() is not None
    if found:
        log.info("invite_revoked", invite_id=invite_id)
    return found


async def delete_expired(db: AsyncSession) -> int:
    """Invites that expired unused. Used ones stay: they say who invited whom."""
    return await rows_affected(
        db, delete(Invite).where(Invite.used_at.is_(None), Invite.expires_at <= func.now())
    )


async def is_open(db: AsyncSession, code: str) -> bool:
    """Whether an invite code can still be used. teimerr_system only."""
    found = await db.scalar(
        select(Invite.id).where(
            Invite.code_hash == hash_secret(code),
            Invite.used_at.is_(None),
            Invite.expires_at > func.now(),
        )
    )
    return found is not None


async def lock_open_invite(db: AsyncSession, code: str) -> Invite | None:
    """The unused, unexpired invite with this code, locked for redemption."""
    return await db.scalar(
        select(Invite)
        .where(
            Invite.code_hash == hash_secret(code),
            Invite.used_at.is_(None),
            Invite.expires_at > func.now(),
        )
        .with_for_update()
    )
