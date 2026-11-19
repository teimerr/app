"""Who signs in, who may sign up, and what a user may do with their account.

A login is an identity at a provider: an issuer and a subject (`sub`). The
first sign-in with an identity creates the user, if the instance's sign-up
mode allows it (decision 0005):

- `open`: anyone becomes a member;
- `invite`: only with an unused invite, which the sign-up uses up. An invite
  made out to an email address works only for a verified login with that email.

Accounts are never joined by email: a provider that vouches for an email
address another user has would otherwise sign into that user's account.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.models import AuthIdentity, IdentityProvider, User, UserRole, UserSettings
from teimerr.services import invites, live_updates
from teimerr.settings import SignupMode

log = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Identity:
    """A login the provider vouched for, read from its verified ID token."""

    provider: IdentityProvider
    issuer: str
    subject: str
    email: str | None
    email_verified: bool
    name: str | None


class Refusal(StrEnum):
    """Why a sign-in was refused. The values are shown to the person, so they name no data."""

    INVITE_REQUIRED = "This server is invite-only. Ask its admin for an invite link."
    INVITE_INVALID = "This invite link has been used, has expired, or was revoked."
    INVITE_FOR_SOMEONE_ELSE = "This invite is for a different email address."
    NO_EMAIL = "The login provider didn't share an email address, which Teimerr needs."


class SignInRefusedError(Exception):
    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.name)
        self.refusal = refusal


@dataclass(frozen=True, slots=True)
class Account:
    id: UUID
    email: str
    display_name: str | None
    role: UserRole


async def find_user(db: AsyncSession, identity: Identity) -> UUID | None:
    """The user this identity signs in as. teimerr_system only."""
    return await db.scalar(
        select(AuthIdentity.user_id).where(
            AuthIdentity.issuer == identity.issuer, AuthIdentity.subject == identity.subject
        )
    )


async def sign_in(
    db: AsyncSession, identity: Identity, *, signup_mode: SignupMode, invite_code: str | None
) -> UUID:
    """The user for this identity, created if sign-up allows it. teimerr_system only."""
    if (user_id := await find_user(db, identity)) is not None:
        log.info("signed_in", user_id=user_id, provider=identity.provider)
        return user_id
    if identity.email is None:
        raise SignInRefusedError(Refusal.NO_EMAIL)
    if signup_mode == "open":
        return await create_user(db, identity, role="member")

    if invite_code is None:
        raise SignInRefusedError(Refusal.INVITE_REQUIRED)
    invite = await invites.lock_open_invite(db, invite_code)
    if invite is None:
        raise SignInRefusedError(Refusal.INVITE_INVALID)
    if invite.email is not None and not (
        identity.email_verified and identity.email.casefold() == invite.email.casefold()
    ):
        raise SignInRefusedError(Refusal.INVITE_FOR_SOMEONE_ELSE)
    user_id = await create_user(db, identity, role="member")
    invite.used_by = user_id
    invite.used_at = datetime.now(UTC)
    await db.flush()
    log.info("invite_redeemed", invite_id=invite.id, user_id=user_id)
    return user_id


async def create_user(db: AsyncSession, identity: Identity, *, role: UserRole) -> UUID:
    """A new user with this identity as their login. teimerr_system only."""
    if identity.email is None:
        raise SignInRefusedError(Refusal.NO_EMAIL)
    user = User(email=identity.email, display_name=identity.name, role=role)
    db.add(user)
    await db.flush()
    db.add_all(
        [
            AuthIdentity(
                user_id=user.id,
                provider=identity.provider,
                issuer=identity.issuer,
                subject=identity.subject,
                email=identity.email,
            ),
            UserSettings(user_id=user.id),
        ]
    )
    await db.flush()
    log.info("user_created", user_id=user.id, role=role, provider=identity.provider)
    return user.id


async def any_users(db: AsyncSession) -> bool:
    return await db.scalar(select(User.id).limit(1)) is not None


async def make_admin(db: AsyncSession, user_id: UUID) -> None:
    """teimerr_system only: users can't change their own role."""
    user = await db.get_one(User, user_id)
    if user.role != "admin":
        user.role = "admin"
        await db.flush()
        log.info("user_made_admin", user_id=user_id)


async def get_account(db: AsyncSession, user_id: UUID) -> Account | None:
    user = await db.get(User, user_id)
    if user is None:
        return None
    return Account(id=user.id, email=user.email, display_name=user.display_name, role=user.role)


async def delete_account(db: AsyncSession, user_id: UUID) -> None:
    """Delete the user and, through the cascades, everything that is theirs.

    Every device's event stream closes once this commits.
    """
    await db.execute(delete(User).where(User.id == user_id))
    await live_updates.notify_account_deleted(db, user_id)
    log.info("account_deleted", user_id=user_id)
