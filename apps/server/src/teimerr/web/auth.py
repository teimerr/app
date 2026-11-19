"""Who is calling: the bearer token on API requests, and per-address rate limits.

An access token alone isn't enough: its session must still be active, so a
revoked session or a deleted account stops working at once, not when the
token expires.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from teimerr.services import accounts, rate_limits, sessions
from teimerr.services.rate_limits import Limit
from teimerr.services.tokens import verify_access_token
from teimerr.web.deps import DatabaseDep, KeysDep, SettingsDep
from teimerr.web.errors import ApiError

_bearer = HTTPBearer(
    auto_error=False, description="An access token from /oauth/token, valid for 15 minutes"
)

log = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Caller:
    user_id: UUID
    session_id: UUID


def _unauthorized(detail: str) -> ApiError:
    return ApiError(401, detail, headers={"WWW-Authenticate": 'Bearer error="invalid_token"'})


async def get_caller(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    database: DatabaseDep,
    settings: SettingsDep,
    keys: KeysDep,
) -> Caller:
    if credentials is None:
        raise ApiError(401, "Sign in first.", headers={"WWW-Authenticate": "Bearer"})
    claims = verify_access_token(keys, settings.base_url, credentials.credentials)
    if claims is None:
        raise _unauthorized("The access token is invalid or has expired.")
    async with database.user_session(claims.user_id) as db:
        active = await sessions.is_active(db, claims.session_id)
    if not active:
        raise _unauthorized("This session was signed out.")
    structlog.contextvars.bind_contextvars(user_id=str(claims.user_id))
    return Caller(user_id=claims.user_id, session_id=claims.session_id)


CallerDep = Annotated[Caller, Depends(get_caller)]


async def get_admin(caller: CallerDep, database: DatabaseDep) -> Caller:
    async with database.user_session(caller.user_id) as db:
        account = await accounts.get_account(db, caller.user_id)
    if account is None or account.role != "admin":
        raise ApiError(403, "Only admins can do this.")
    return caller


AdminDep = Annotated[Caller, Depends(get_admin)]


def rate_limited(limit: Limit) -> Any:
    """A route dependency that answers 429 once an address goes over `limit`."""

    async def check(request: Request, database: DatabaseDep, keys: KeysDep) -> None:
        # The proxy's X-Forwarded-For when it is trusted (TRUSTED_PROXIES), else the peer.
        client = request.client.host if request.client else "unknown"
        async with database.system_session() as db:
            retry_after = await rate_limits.hit(db, keys, limit, client)
        if retry_after is not None:
            log.warning("rate_limited", limit=limit.name)
            raise ApiError(
                429,
                "Too many requests. Try again shortly.",
                headers={"Retry-After": str(retry_after)},
            )

    dependency: Callable[..., Awaitable[None]] = check
    return Depends(dependency)
