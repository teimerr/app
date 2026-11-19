"""Sending through Expo's real push API, without a phone.

Expo answers a well-formed token it doesn't know with a DeviceNotRegistered
ticket (checked 2026-11-19), so a made-up token takes the whole path:
registration, the request, Expo's answer and the token's deletion. These
tests need the internet, so they run only on request:
`uv run pytest --expo -m expo`.
"""

from uuid import UUID

import httpx2
import pytest
from sqlalchemy import func, select

from factories import device_session, expo_token
from teimerr.db.database import Database
from teimerr.db.models import PushDevice
from teimerr.jobs import HTTP_TIMEOUT, UserScope
from teimerr.services import expo, push

pytestmark = [pytest.mark.anyio, pytest.mark.db, pytest.mark.expo]


async def test_expo_reports_a_made_up_token_and_it_is_deleted(
    database: Database, alice: UUID
) -> None:
    session = device_session(alice)
    async with database.system_session() as db:
        db.add(session)
    async with database.system_session() as db:
        await push.register(db, user_id=alice, session_id=session.id, token=expo_token())

    async with httpx2.AsyncClient(timeout=HTTP_TIMEOUT.total_seconds()) as http:
        await push.send(UserScope(alice, database, http), push.TEST_NOTIFICATION)

    async with database.user_session(alice) as db:
        assert await db.scalar(select(func.count()).select_from(PushDevice)) == 0


async def test_expo_has_no_receipt_for_an_unknown_id() -> None:
    async with httpx2.AsyncClient(timeout=HTTP_TIMEOUT.total_seconds()) as http:
        found = await expo.receipts(http, ["00000000-0000-0000-0000-000000000000"])

    assert found == {}
