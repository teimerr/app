"""The signed-in user's account and devices."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from teimerr.db.models import Client, UserRole
from teimerr.services import accounts, push, sessions
from teimerr.web.auth import CallerDep, unauthorized
from teimerr.web.deps import DatabaseDep
from teimerr.web.errors import ApiError

router = APIRouter(prefix="/me", tags=["account"])


class Me(BaseModel):
    id: UUID
    email: str
    display_name: str | None
    role: UserRole = Field(description="Admins can invite people and change the login providers")


class DeviceSession(BaseModel):
    id: UUID
    client: Client
    device_name: str | None
    created_at: datetime
    last_used_at: datetime = Field(description="When the device last refreshed its token")
    current: bool = Field(description="Whether this is the session making the request")


@router.get("")
async def get_me(caller: CallerDep, database: DatabaseDep) -> Me:
    async with database.user_session(caller.user_id) as db:
        account = await accounts.get_account(db, caller.user_id)
    if account is None:
        raise ApiError(404, "The account no longer exists.")
    return Me(
        id=account.id, email=account.email, display_name=account.display_name, role=account.role
    )


@router.delete("", status_code=204)
async def delete_me(caller: CallerDep, database: DatabaseDep) -> None:
    """Delete the account and everything in it, on every device. It can't be undone."""
    async with database.user_session(caller.user_id) as db:
        await accounts.delete_account(db, caller.user_id)


@router.get("/sessions")
async def list_sessions(caller: CallerDep, database: DatabaseDep) -> list[DeviceSession]:
    """The devices signed in to this account, newest first."""
    async with database.user_session(caller.user_id) as db:
        found = await sessions.list_sessions(db)
    return [
        DeviceSession(
            id=session.id,
            client=session.client,
            device_name=session.device_name,
            created_at=session.created_at,
            last_used_at=session.last_used_at,
            current=session.id == caller.session_id,
        )
        for session in found
    ]


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(session_id: UUID, caller: CallerDep, database: DatabaseDep) -> None:
    """Sign a device out. Its tokens stop working at once."""
    async with database.user_session(caller.user_id) as db:
        revoked = await sessions.revoke_session(db, session_id)
    if not revoked:
        raise ApiError(404, "No such active session.")


class PushToken(BaseModel):
    token: str = Field(
        pattern=push.TOKEN_PATTERN,
        description="The device's Expo push token, from expo-notifications",
        examples=["ExponentPushToken[xxxxxxxxxxxxxxxxxxxxxx]"],
    )


class PushTest(BaseModel):
    devices: int = Field(description="How many of the account's devices the notification goes to")


@router.put("/push-token", status_code=204)
async def register_push_token(body: PushToken, caller: CallerDep, database: DatabaseDep) -> None:
    """Send notifications to this device. Call it on every start: the token can change.

    A session holds one token, so this replaces any earlier one. A token
    registered by another session moves here: one device, one account.
    """
    async with database.system_session() as db:
        try:
            await push.register(
                db, user_id=caller.user_id, session_id=caller.session_id, token=body.token
            )
        except push.RegistrationRefusedError as refused:
            match refused.refusal:
                case push.Refusal.WEB_SESSION:
                    raise ApiError(409, refused.refusal.value) from refused
                case push.Refusal.SESSION_ENDED:
                    raise unauthorized(refused.refusal.value) from refused


@router.delete("/push-token", status_code=204)
async def remove_push_token(caller: CallerDep, database: DatabaseDep) -> None:
    """Stop sending notifications to this device."""
    async with database.user_session(caller.user_id) as db:
        await push.remove(db, caller.session_id)


@router.post("/test-push", status_code=202)
async def send_test_push(caller: CallerDep, database: DatabaseDep) -> PushTest:
    """Send a test notification to every device of this account that has notifications on.

    Taps while one is still waiting to be sent send nothing more.
    """
    async with database.user_session(caller.user_id) as db:
        devices = await push.send_test(db, caller.user_id)
    if devices == 0:
        raise ApiError(409, "No device of this account has notifications on.")
    return PushTest(devices=devices)
