"""Invite links, which let a new person sign up on an invite-only instance (decision 0005).

Admins create, list and revoke invites as themselves (teimerr_app, admin-only
by policy). Redemption happens during sign-up, as teimerr_system, in
`teimerr.services.accounts`.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.models import Invite
from teimerr.services.tokens import hash_secret, new_secret

INVITE_LIFETIME = timedelta(days=7)

log = structlog.stdlib.get_logger(__name__)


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
    deleted = await db.execute(
        delete(Invite)
        .where(Invite.used_at.is_(None), Invite.expires_at <= func.now())
        .returning(Invite.id)
    )
    return len(deleted.all())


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
