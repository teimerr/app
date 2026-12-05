import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from support import add_user
from teimerr.db.database import Database
from teimerr.db.models import Invite
from teimerr.services import invites


@pytest.mark.anyio
@pytest.mark.db
async def test_two_admins_can_create_only_one_pending_invite_for_an_email(
    database: Database,
) -> None:
    first = await add_user(database, "invite-first-admin", role="admin")
    second = await add_user(database, "invite-second-admin", role="admin")

    async def issue(admin: UUID, email: str) -> bool:
        try:
            async with database.user_session(admin) as db:
                await invites.create_invite(db, created_by=admin, email=email)
        except invites.EmailAlreadyInvitedError:
            return False
        return True

    results = await asyncio.gather(
        issue(first, f"straße-{first}@example.com"),
        issue(second, f"STRASSE-{first}@example.com"),
    )

    assert sorted(results) == [False, True]


@pytest.mark.anyio
@pytest.mark.db
async def test_an_expired_invite_can_be_replaced(database: Database) -> None:
    admin = await add_user(database, "invite-expiration-admin", role="admin")
    email = f"{admin}@example.com"
    async with database.user_session(admin) as db:
        original, _ = await invites.create_invite(db, created_by=admin, email=email)
    async with database.system_session() as db:
        expired = await db.get_one(Invite, original.id)
        expired.expires_at = datetime.now(UTC) - timedelta(seconds=1)

    async with database.user_session(admin) as db:
        replacement, _ = await invites.create_invite(db, created_by=admin, email=email)

    assert replacement.id != original.id


@pytest.mark.anyio
@pytest.mark.db
async def test_an_admin_cannot_invite_their_own_email(database: Database) -> None:
    admin = await add_user(database, "invite-own-email-admin", role="admin")

    with pytest.raises(invites.OwnEmailError):
        async with database.user_session(admin) as db:
            await invites.create_invite(
                db, created_by=admin, email="INVITE-OWN-EMAIL-ADMIN@example.com"
            )

    async with database.user_session(admin) as db:
        made = [invite for invite in await invites.list_invites(db) if invite.created_by == admin]
    assert made == []
