"""GET /api/v1/events: the live-update stream, end to end on a real server."""

import asyncio
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy import update

from support import EventStream, SignedIn, serving, sign_in_directly
from teimerr.db.database import Database
from teimerr.db.models import DeviceSession
from teimerr.services import live_updates, tokens
from teimerr.services.keys import InstanceKeys
from teimerr.settings import Settings
from teimerr.web.live import LiveHub
from teimerr.web.routes.v1 import events

pytestmark = [pytest.mark.anyio, pytest.mark.db]


@pytest.fixture
async def server(app: FastAPI) -> AsyncGenerator[httpx2.AsyncClient]:
    async with serving(app) as base_url, httpx2.AsyncClient(base_url=base_url) as client:
        yield client


@asynccontextmanager
async def _stream(
    client: httpx2.AsyncClient, headers: dict[str, str]
) -> AsyncGenerator[EventStream]:
    async with client.stream("GET", "/api/v1/events", headers=headers) as response:
        assert response.status_code == 200, await response.aread()
        yield EventStream(response)


async def _notify(database: Database, user_id: uuid.UUID, task_id: uuid.UUID) -> None:
    async with database.user_session(user_id) as db:
        await live_updates.notify_user(db, user_id, "task", task_id)


def _changed(task_id: uuid.UUID) -> dict[str, str]:
    return {"type": "changed", "resource": "task", "id": str(task_id)}


async def test_the_stream_says_ready_then_what_changed_for_its_user(
    server: httpx2.AsyncClient,
    database: Database,
    settings: Settings,
    alice: uuid.UUID,
    bob: uuid.UUID,
) -> None:
    signed_in = await sign_in_directly(database, settings, alice)
    bobs_task, alices_task = uuid.uuid7(), uuid.uuid7()

    async with _stream(server, signed_in.headers) as stream:
        assert stream.response.headers["content-type"].startswith("text/event-stream")
        assert await stream.next() == {"type": "ready"}
        await _notify(database, bob, bobs_task)
        await _notify(database, alice, alices_task)

        assert await stream.next() == _changed(alices_task)


async def test_the_stream_needs_a_signed_in_session(server: httpx2.AsyncClient) -> None:
    response = await server.get("/api/v1/events")

    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"


async def test_revoking_the_session_ends_its_stream(
    server: httpx2.AsyncClient, database: Database, settings: Settings, alice: uuid.UUID
) -> None:
    phone = await sign_in_directly(database, settings, alice)
    web = await sign_in_directly(database, settings, alice, client="web")

    async with _stream(server, phone.headers) as stream, _stream(server, web.headers) as other:
        assert await stream.next() == {"type": "ready"}
        assert await other.next() == {"type": "ready"}
        revoked = await server.delete(
            f"/api/v1/me/sessions/{phone.session_id}", headers=web.headers
        )
        assert revoked.status_code == 204

        assert await stream.next() is None
        assert await other.next() == {
            "type": "changed",
            "resource": "session",
            "id": str(phone.session_id),
        }
    assert (await server.get("/api/v1/events", headers=phone.headers)).status_code == 401


async def test_deleting_the_account_ends_its_streams(
    server: httpx2.AsyncClient, database: Database, settings: Settings, bob: uuid.UUID
) -> None:
    signed_in = await sign_in_directly(database, settings, bob)

    async with _stream(server, signed_in.headers) as stream:
        assert await stream.next() == {"type": "ready"}
        assert (await server.delete("/api/v1/me", headers=signed_in.headers)).status_code == 204

        assert await stream.next() is None


async def test_the_stream_outlives_the_access_token_that_opened_it(
    server: httpx2.AsyncClient, database: Database, settings: Settings, alice: uuid.UUID
) -> None:
    signed_in = await sign_in_directly(database, settings, alice)
    # A token that expires two seconds from now, counting the verifier's leeway.
    issued = int(time.time()) - tokens.ACCESS_TOKEN_SECONDS - 30 + 2
    short_lived = tokens.issue_access_token(
        InstanceKeys.from_settings(settings),
        settings.base_url,
        user_id=alice,
        session_id=signed_in.session_id,
        client_id="teimerr-ios",
        now=issued,
    )
    headers = {"Authorization": f"Bearer {short_lived}"}
    task_id = uuid.uuid7()

    async with _stream(server, headers) as stream:
        assert await stream.next() == {"type": "ready"}
        await asyncio.sleep(3)
        assert (await server.get("/api/v1/me", headers=headers)).status_code == 401
        await _notify(database, alice, task_id)

        assert await stream.next() == _changed(task_id)


async def _expire_in(database: Database, signed_in: SignedIn, delay: timedelta) -> None:
    async with database.system_session() as db:
        await db.execute(
            update(DeviceSession)
            .where(DeviceSession.id == signed_in.session_id)
            .values(expires_at=datetime.now(UTC) + delay)
        )


async def test_the_stream_ends_when_the_session_expires(
    server: httpx2.AsyncClient, database: Database, settings: Settings, alice: uuid.UUID
) -> None:
    signed_in = await sign_in_directly(database, settings, alice)
    await _expire_in(database, signed_in, timedelta(seconds=1))

    async with _stream(server, signed_in.headers) as stream:
        assert await stream.next() == {"type": "ready"}

        assert await stream.next() is None


async def test_a_session_refreshed_in_time_keeps_its_stream(
    server: httpx2.AsyncClient, database: Database, settings: Settings, alice: uuid.UUID
) -> None:
    signed_in = await sign_in_directly(database, settings, alice)
    await _expire_in(database, signed_in, timedelta(seconds=1))
    task_id = uuid.uuid7()

    async with _stream(server, signed_in.headers) as stream:
        assert await stream.next() == {"type": "ready"}
        await _expire_in(database, signed_in, timedelta(days=90))
        await asyncio.sleep(1.5)
        await _notify(database, alice, task_id)

        assert await stream.next() == _changed(task_id)


async def test_a_quiet_stream_gets_heartbeats(
    server: httpx2.AsyncClient,
    database: Database,
    settings: Settings,
    alice: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(events, "HEARTBEAT", timedelta(milliseconds=200))
    signed_in = await sign_in_directly(database, settings, alice)

    async with _stream(server, signed_in.headers) as stream:
        assert await stream.next() == {"type": "ready"}

        assert await stream.next(within=2) == {"type": "heartbeat"}


async def test_no_stream_opens_while_live_updates_are_down(
    server: httpx2.AsyncClient,
    database: Database,
    settings: Settings,
    alice: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unavailable(*_args: object) -> None:
        return None

    monkeypatch.setattr(LiveHub, "open", unavailable)
    signed_in = await sign_in_directly(database, settings, alice)

    response = await server.get("/api/v1/events", headers=signed_in.headers)

    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert response.headers["content-type"] == "application/problem+json"
