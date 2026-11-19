"""Rows for tests. ROW_FACTORIES has one entry per table with a user_id column."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4, uuid7

from teimerr.db.database import Database
from teimerr.db.models import (
    AuthIdentity,
    Base,
    DeviceSession,
    OAuthCode,
    PushDevice,
    RefreshToken,
    Task,
    User,
    UserRole,
    UserSettings,
)


def device_session(user_id: UUID) -> DeviceSession:
    return DeviceSession(
        id=uuid7(),
        user_id=user_id,
        client="ios",
        expires_at=datetime.now(UTC) + timedelta(days=30),
    )


def expo_token() -> str:
    return f"ExponentPushToken[{uuid4().hex}]"


def _refresh_token(user_id: UUID) -> list[Base]:
    session = device_session(user_id)
    return [session, RefreshToken(user_id=user_id, session_id=session.id, token_hash=uuid4().bytes)]


def _oauth_code(user_id: UUID) -> list[Base]:
    return [
        OAuthCode(
            user_id=user_id,
            code_hash=uuid4().bytes,
            client_id="teimerr-ios",
            redirect_uri="teimerr://auth",
            code_challenge="x" * 43,
            code_challenge_method="S256",
            expires_at=datetime.now(UTC) + timedelta(minutes=2),
        )
    ]


def _push_device(user_id: UUID) -> list[Base]:
    session = device_session(user_id)
    device = PushDevice(
        user_id=user_id, session_id=session.id, platform="ios", expo_token=expo_token()
    )
    return [session, device]


# The rows to add for one user; the last is a row of the table it is keyed by.
ROW_FACTORIES: dict[str, Callable[[UUID], list[Base]]] = {
    "user_settings": lambda user_id: [UserSettings(user_id=user_id)],
    "auth_identities": lambda user_id: [
        AuthIdentity(
            user_id=user_id,
            provider="google",
            issuer="https://accounts.google.com",
            subject=uuid4().hex,
        )
    ],
    "device_sessions": lambda user_id: [device_session(user_id)],
    "refresh_tokens": _refresh_token,
    "oauth_codes": _oauth_code,
    "push_devices": _push_device,
    "tasks": lambda user_id: [Task(user_id=user_id, title="Water the plants")],
}


async def new_user(database: Database, role: UserRole = "member") -> UUID:
    async with database.system_session() as session:
        user = User(email=f"{uuid4().hex}@example.com", role=role)
        session.add(user)
        await session.flush()
        return user.id
