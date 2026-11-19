"""Who is calling: the bearer token on API requests, and per-address rate limits.

An access token alone isn't enough: its session must still be active, so a
revoked session or a deleted account stops working at once, not when the
token expires.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal
from uuid import UUID

import structlog
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from teimerr.services import accounts, rate_limits, sessions
from teimerr.services.rate_limits import Limit
from teimerr.services.tokens import verify_access_token
from teimerr.web import pages
from teimerr.web.deps import DatabaseDep, KeysDep, SettingsDep
from teimerr.web.errors import ApiError, problem_response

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


type Answer = Literal["api", "oauth", "page"]


class RateLimitedError(Exception):
    """An address went over a limit. Answered in the form its route speaks."""

    def __init__(self, retry_after: int, answer: Answer) -> None:
        super().__init__(retry_after, answer)
        self.retry_after = retry_after
        self.answer = answer


def rate_limited(limit: Limit, *, answer: Answer) -> Any:
    """A route dependency that answers 429 once an address goes over `limit`.

    `answer` is how the route reports errors: a problem (API), an OAuth error
    (/oauth/token, /oauth/revoke) or an HTML page (login, setup, invite).
    """

    async def check(request: Request, database: DatabaseDep, keys: KeysDep) -> None:
        # The proxy's X-Forwarded-For when it is trusted (TRUSTED_PROXIES), else the peer.
        client = request.client.host if request.client else "unknown"
        async with database.system_session() as db:
            retry_after = await rate_limits.hit(db, keys, limit, client)
        if retry_after is not None:
            log.warning("rate_limited", limit=limit.name)
            raise RateLimitedError(retry_after, answer)

    dependency: Callable[..., Awaitable[None]] = check
    return Depends(dependency)


_SLOW_DOWN = "Too many requests from this network. Try again shortly."


def install_rate_limit_handler(app: FastAPI) -> None:
    @app.exception_handler(RateLimitedError)
    async def rate_limited_handler(_request: Request, error: RateLimitedError) -> Response:
        headers = {"Retry-After": str(error.retry_after)}
        if error.answer == "oauth":
            return JSONResponse(
                {"error": "temporarily_unavailable", "error_description": _SLOW_DOWN},
                status_code=429,
                headers={**headers, "Cache-Control": "no-store"},
            )
        if error.answer == "page":
            response = pages.message("Slow down", _SLOW_DOWN, status=429)
            response.headers.update(headers)
            return response
        return problem_response(429, _SLOW_DOWN, headers=headers)
