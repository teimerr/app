"""What admins do from the app: invite people.

Changing the login providers from the app arrives with the web app's setup
screen (Phase 0.7).
"""

from datetime import datetime
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from teimerr.services import invites
from teimerr.services.invites import InviteInfo
from teimerr.web.auth import AdminDep
from teimerr.web.deps import DatabaseDep, SettingsDep
from teimerr.web.errors import ApiError

router = APIRouter(prefix="/admin", tags=["admin"])


def invite_url(base_url: str, code: str) -> str:
    """The web app's invite screen (Phase 0.7). The code is in the query string,
    which the access log leaves out."""
    return f"{base_url}/invite?{urlencode({'code': code})}"


class InviteRequest(BaseModel):
    email: str | None = Field(
        default=None,
        max_length=320,
        pattern=r"^[^@\s]+@[^@\s]+$",
        description="If set, only a login with this verified email address can use the invite",
    )


class Invite(BaseModel):
    id: UUID
    email: str | None
    created_by: UUID
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None


class NewInvite(Invite):
    url: str = Field(description="The one-time link to send. It is shown only now.")


def _invite(info: InviteInfo) -> Invite:
    return Invite(
        id=info.id,
        email=info.email,
        created_by=info.created_by,
        created_at=info.created_at,
        expires_at=info.expires_at,
        used_at=info.used_at,
    )


@router.post("/invites", status_code=201)
async def create_invite(
    body: InviteRequest, admin: AdminDep, database: DatabaseDep, settings: SettingsDep
) -> NewInvite:
    """A one-time link that lets one person sign up. It is valid for 7 days."""
    async with database.user_session(admin.user_id) as db:
        info, code = await invites.create_invite(db, created_by=admin.user_id, email=body.email)
    return NewInvite(**_invite(info).model_dump(), url=invite_url(settings.base_url, code))


@router.get("/invites")
async def list_invites(admin: AdminDep, database: DatabaseDep) -> list[Invite]:
    async with database.user_session(admin.user_id) as db:
        found = await invites.list_invites(db)
    return [_invite(info) for info in found]


@router.delete("/invites/{invite_id}", status_code=204)
async def revoke_invite(invite_id: UUID, admin: AdminDep, database: DatabaseDep) -> None:
    async with database.user_session(admin.user_id) as db:
        revoked = await invites.revoke_invite(db, invite_id)
    if not revoked:
        raise ApiError(404, "No such invite.")
