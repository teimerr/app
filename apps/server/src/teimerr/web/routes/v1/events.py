"""Live updates: a stream of server-sent events telling the app what to refetch.

The stream belongs to the device session, not to the access token that opened
it (decision 0024). The token is checked once, when the stream opens; the
stream then stays open past the token's 15 minutes, until the session is
revoked, expires or goes with the account. A new token can't be handed to an
open stream, and reconnecting every 15 minutes would cost a refetch each time.
"""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, Field

from teimerr.services import sessions
from teimerr.services.live_updates import Resource
from teimerr.web.auth import CallerDep, unauthorized
from teimerr.web.deps import DatabaseDep, LiveHubDep
from teimerr.web.errors import ApiError
from teimerr.web.live import Stream

router = APIRouter(prefix="/events", tags=["live updates"])

# Keeps proxies from closing a quiet stream, and lets the app notice a dead one.
HEARTBEAT = timedelta(seconds=25)
_RETRY_AFTER_SECONDS = 5


class Ready(BaseModel):
    """The stream is open. Refetch what is on screen now; from here on, `changed` says what."""

    type: Literal["ready"]


class Changed(BaseModel):
    """Something of the user's changed: refetch what shows it."""

    type: Literal["changed"]
    resource: Resource = Field(description="What kind of thing changed")
    id: UUID = Field(description="Which one; fetch it again, or drop it if it is gone")


class Heartbeat(BaseModel):
    """Sent every 25 s while nothing else is. A minute without any event: reconnect."""

    type: Literal["heartbeat"]


LiveEvent = Annotated[Ready | Changed | Heartbeat, Field(discriminator="type")]


@dataclass(slots=True)
class _OpenStream:
    stream: Stream
    session_expires_at: datetime


async def _open_stream(
    caller: CallerDep, hub: LiveHubDep, database: DatabaseDep
) -> AsyncGenerator[_OpenStream]:
    stream = await hub.open(caller.user_id, caller.session_id)
    if stream is None:
        raise ApiError(
            503,
            "Live updates are unavailable right now. Try again shortly.",
            headers={"Retry-After": str(_RETRY_AFTER_SECONDS)},
        )
    try:
        # The stream hears of a session ending only from now on, so check the
        # session again: it may have ended since the token was checked.
        async with database.user_session(caller.user_id) as db:
            expires_at = await sessions.active_until(db, caller.session_id)
        if expires_at is None:
            raise unauthorized("This session was signed out.")
        yield _OpenStream(stream, expires_at)
    finally:
        hub.discard(stream)


@router.get("", response_class=EventSourceResponse)
async def events(
    opened: Annotated[_OpenStream, Depends(_open_stream)], database: DatabaseDep
) -> AsyncIterable[LiveEvent]:
    """Server-sent events, each a JSON object in `data`, until the session ends.

    The first event is `ready`; refetch then, and after every reconnect,
    because changes made while disconnected are not sent again. The server
    closes the stream when the session is revoked or expires (reconnecting
    then gets a 401), and when it restarts or loses its database connection
    (reconnect with backoff; a 503 means try again shortly).
    """
    stream = opened.stream
    yield Ready(type="ready")
    while True:
        if datetime.now(UTC) >= opened.session_expires_at:
            # Expired, unless the device refreshed its tokens in the meantime.
            async with database.user_session(stream.user_id) as db:
                expires_at = await sessions.active_until(db, stream.session_id)
            if expires_at is None:
                return
            opened.session_expires_at = expires_at
        wait = min(HEARTBEAT, opened.session_expires_at - datetime.now(UTC))
        try:
            async with asyncio.timeout(max(wait.total_seconds(), 0)):
                change = await stream.next()
        except TimeoutError:
            if wait == HEARTBEAT:
                yield Heartbeat(type="heartbeat")
            continue
        if change is None:
            return
        yield Changed(type="changed", resource=change.resource, id=change.id)
