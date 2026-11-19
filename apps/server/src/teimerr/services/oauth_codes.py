"""One-time authorization codes from /oauth/authorize (RFC 6749 §4.1.2).

A code is bound to the user, the client, the redirect URI and the PKCE
challenge, lives two minutes, and is deleted when it is swapped for tokens.
Only its hash is stored.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.models import OAuthCode
from teimerr.services.tokens import hash_secret

CODE_LIFETIME = timedelta(minutes=2)


@dataclass(frozen=True, slots=True)
class AuthorizationCode:
    id: UUID
    user_id: UUID
    client_id: str
    redirect_uri: str
    code_challenge: str
    code_challenge_method: str


async def save_code(
    db: AsyncSession,
    *,
    code: str,
    user_id: UUID,
    client_id: str,
    redirect_uri: str,
    code_challenge: str,
    code_challenge_method: str,
) -> None:
    db.add(
        OAuthCode(
            user_id=user_id,
            code_hash=hash_secret(code),
            client_id=client_id,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
            expires_at=datetime.now(UTC) + CODE_LIFETIME,
        )
    )
    await db.flush()


async def find_code(db: AsyncSession, code: str, client_id: str) -> AuthorizationCode | None:
    """An unexpired code issued to this client, locked so it can be swapped only once."""
    row = await db.scalar(
        select(OAuthCode)
        .where(
            OAuthCode.code_hash == hash_secret(code),
            OAuthCode.client_id == client_id,
            OAuthCode.expires_at > func.now(),
        )
        .with_for_update()
    )
    if row is None:
        return None
    return AuthorizationCode(
        id=row.id,
        user_id=row.user_id,
        client_id=row.client_id,
        redirect_uri=row.redirect_uri,
        code_challenge=row.code_challenge,
        code_challenge_method=row.code_challenge_method,
    )


async def delete_code(db: AsyncSession, code_id: UUID) -> None:
    await db.execute(delete(OAuthCode).where(OAuthCode.id == code_id))


async def delete_expired(db: AsyncSession) -> int:
    """Codes nobody swapped in time. teimerr_system only; for housekeeping."""
    deleted = await db.execute(
        delete(OAuthCode).where(OAuthCode.expires_at <= func.now()).returning(OAuthCode.id)
    )
    return len(deleted.all())
