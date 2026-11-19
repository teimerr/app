"""Push tokens and notifications, against a fake Expo (`support.FakeExpo`).

The real Expo is called only by test_push_expo.py, which runs with --expo.
"""

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx2
import psycopg
import pytest
from sqlalchemy import select, update

from factories import device_session, expo_token, new_user
from support import (
    FakeExpo,
    LogCapture,
    eventually,
    make_due,
    make_settings,
    queued_jobs,
    run_until_idle,
)
from teimerr.db.database import Database
from teimerr.db.models import Client, DeviceSession, PushDevice
from teimerr.jobs import UserScope
from teimerr.services import expo, push, sessions
from teimerr.services.push import Receipts, Refusal, RegistrationRefusedError

pytestmark = [pytest.mark.anyio, pytest.mark.db]


@dataclass(frozen=True)
class Phone:
    session_id: UUID
    token: str


@pytest.fixture
async def users(fresh_database: Database) -> tuple[UUID, UUID]:
    return await new_user(fresh_database), await new_user(fresh_database)


@pytest.fixture
def fake_expo() -> FakeExpo:
    return FakeExpo()


@pytest.fixture
async def http(fake_expo: FakeExpo) -> AsyncGenerator[httpx2.AsyncClient]:
    async with httpx2.AsyncClient(transport=fake_expo.transport()) as client:
        yield client


async def _signed_in(database: Database, user_id: UUID, client: Client = "ios") -> UUID:
    session = device_session(user_id)
    session.client = client
    async with database.system_session() as db:
        db.add(session)
    return session.id


async def _register(database: Database, user_id: UUID, session_id: UUID, token: str) -> None:
    async with database.system_session() as db:
        await push.register(db, user_id=user_id, session_id=session_id, token=token)


async def _phone(
    database: Database, fake_expo: FakeExpo, user_id: UUID, client: Client = "ios"
) -> Phone:
    """A signed-in phone with notifications on, which Expo can reach."""
    phone = Phone(await _signed_in(database, user_id, client), expo_token())
    await _register(database, user_id, phone.session_id, phone.token)
    fake_expo.devices.add(phone.token)
    return phone


async def _devices(database: Database) -> list[PushDevice]:
    async with database.system_session() as db:
        return list(await db.scalars(select(PushDevice).order_by(PushDevice.id)))


# Registering.


async def test_a_token_is_stored_with_its_sessions_platform(
    fresh_database: Database, fake_expo: FakeExpo, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    phone = await _phone(fresh_database, fake_expo, alice, client="android")

    [device] = await _devices(fresh_database)
    assert (device.user_id, device.session_id, device.platform, device.expo_token) == (
        alice,
        phone.session_id,
        "android",
        phone.token,
    )


async def test_registering_the_same_token_again_changes_nothing(
    fresh_database: Database, fake_expo: FakeExpo, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    phone = await _phone(fresh_database, fake_expo, alice)
    [before] = await _devices(fresh_database)

    await _register(fresh_database, alice, phone.session_id, phone.token)

    [after] = await _devices(fresh_database)
    assert (after.id, after.created_at) == (before.id, before.created_at)


async def test_a_new_token_replaces_the_sessions_old_one(
    fresh_database: Database, fake_expo: FakeExpo, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    phone = await _phone(fresh_database, fake_expo, alice)
    [before] = await _devices(fresh_database)
    new_token = expo_token()

    await _register(fresh_database, alice, phone.session_id, new_token)

    [after] = await _devices(fresh_database)
    assert after.expo_token == new_token
    assert after.id != before.id


async def test_a_token_moves_to_the_session_that_registers_it_last(
    fresh_database: Database, fake_expo: FakeExpo, users: tuple[UUID, UUID], logs: LogCapture
) -> None:
    # Alice signed out while offline, so her session lives on; Bob signs in on her phone.
    alice, bob = users
    alices = await _phone(fresh_database, fake_expo, alice)
    bobs_session = await _signed_in(fresh_database, bob)

    await _register(fresh_database, bob, bobs_session, alices.token)

    [device] = await _devices(fresh_database)
    assert (device.user_id, device.session_id) == (bob, bobs_session)
    assert logs.events("push_token_registered")[-1]["moved"] == 1


async def test_a_web_session_cannot_register(
    fresh_database: Database, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    session_id = await _signed_in(fresh_database, alice, client="web")

    with pytest.raises(RegistrationRefusedError) as refused:
        await _register(fresh_database, alice, session_id, expo_token())

    assert refused.value.refusal == Refusal.WEB_SESSION
    assert await _devices(fresh_database) == []


async def test_a_token_cannot_be_registered_for_another_users_session(
    fresh_database: Database, users: tuple[UUID, UUID]
) -> None:
    alice, bob = users
    alices_session = await _signed_in(fresh_database, alice)

    with pytest.raises(RegistrationRefusedError) as refused:
        await _register(fresh_database, bob, alices_session, expo_token())

    assert refused.value.refusal == Refusal.SESSION_ENDED
    assert await _devices(fresh_database) == []


async def test_a_signed_out_session_cannot_take_a_token(
    fresh_database: Database, fake_expo: FakeExpo, users: tuple[UUID, UUID]
) -> None:
    # The sign-out committed between the request's token check and registering.
    alice, bob = users
    bobs = await _phone(fresh_database, fake_expo, bob)
    alices_session = await _signed_in(fresh_database, alice)
    async with fresh_database.user_session(alice) as db:
        await sessions.revoke_session(db, alices_session)

    with pytest.raises(RegistrationRefusedError) as refused:
        await _register(fresh_database, alice, alices_session, bobs.token)

    assert refused.value.refusal == Refusal.SESSION_ENDED
    [device] = await _devices(fresh_database)
    assert device.session_id == bobs.session_id


def _waiting_for_a_lock(url: str) -> bool:
    with psycopg.connect(url) as conn:
        row = conn.execute(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = current_database() AND wait_event_type = 'Lock'"
        ).fetchone()
    return row is not None and row[0] > 0


async def test_a_token_two_sessions_register_at_once_goes_to_the_later(
    fresh_database: Database, fresh_url: str, users: tuple[UUID, UUID]
) -> None:
    alice, bob = users
    alices_session = await _signed_in(fresh_database, alice)
    bobs_session = await _signed_in(fresh_database, bob)
    token = expo_token()

    async with fresh_database.system_session() as first:
        await push.register(first, user_id=alice, session_id=alices_session, token=token)
        # Bob registers the same token before Alice's registration commits.
        later = asyncio.create_task(_register(fresh_database, bob, bobs_session, token))
        await eventually(lambda: _waiting_for_a_lock(fresh_url))
    await later

    [device] = await _devices(fresh_database)
    assert (device.user_id, device.session_id) == (bob, bobs_session)


async def test_signing_out_deletes_the_token(
    fresh_database: Database, fake_expo: FakeExpo, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    signed_out = await _phone(fresh_database, fake_expo, alice)
    other = await _phone(fresh_database, fake_expo, alice)

    async with fresh_database.user_session(alice) as db:
        assert await sessions.revoke_session(db, signed_out.session_id)

    assert [d.session_id for d in await _devices(fresh_database)] == [other.session_id]


async def test_a_user_can_turn_notifications_off_for_a_device(
    fresh_database: Database, fake_expo: FakeExpo, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    phone = await _phone(fresh_database, fake_expo, alice)

    async with fresh_database.user_session(alice) as db:
        await push.remove(db, phone.session_id)

    assert await _devices(fresh_database) == []


# Sending.


async def test_a_notification_goes_to_the_devices_of_active_sessions(
    fresh_database: Database,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
) -> None:
    alice, bob = users
    phone = await _phone(fresh_database, fake_expo, alice)
    tablet = await _phone(fresh_database, fake_expo, alice, client="android")
    expired = await _phone(fresh_database, fake_expo, alice)
    revoked = await _phone(fresh_database, fake_expo, alice)
    await _phone(fresh_database, fake_expo, bob)
    async with fresh_database.system_session() as db:
        # As if the session ended without going through the session service.
        await db.execute(
            update(DeviceSession)
            .where(DeviceSession.id == expired.session_id)
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await db.execute(
            update(DeviceSession)
            .where(DeviceSession.id == revoked.session_id)
            .values(revoked_at=datetime.now(UTC))
        )

    await push.send(UserScope(alice, fresh_database, http), push.TEST_NOTIFICATION)

    assert sorted(m["to"] for m in fake_expo.sent) == sorted([phone.token, tablet.token])
    assert fake_expo.sent[0] == {
        "to": fake_expo.sent[0]["to"],
        "title": "Teimerr",
        "body": "Notifications work on this device.",
        "data": {"kind": "test"},
        "sound": "default",
    }


async def test_accepted_notifications_get_their_receipts_checked_later(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
) -> None:
    alice, _ = users
    await _phone(fresh_database, fake_expo, alice)
    await _phone(fresh_database, fake_expo, alice)

    await push.send(UserScope(alice, fresh_database, http), push.TEST_NOTIFICATION)

    [check] = queued_jobs(fresh_url, "check_push_receipts")
    devices = {str(d.id) for d in await _devices(fresh_database)}
    assert check.args["user_id"] == str(alice)
    assert set(check.args["args"]["devices"].values()) == devices
    assert 14 * 60 < check.due_in <= push.RECEIPT_DELAY.total_seconds()


async def test_a_token_expo_no_longer_knows_is_deleted_at_once(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
) -> None:
    alice, _ = users
    uninstalled = await _phone(fresh_database, fake_expo, alice)
    fake_expo.devices.remove(uninstalled.token)

    await push.send(UserScope(alice, fresh_database, http), push.TEST_NOTIFICATION)

    assert await _devices(fresh_database) == []
    assert queued_jobs(fresh_url, "check_push_receipts") == []


async def test_other_errors_keep_the_token_and_log_no_token_or_text(
    fresh_database: Database,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    alice, _ = users
    phone = await _phone(fresh_database, fake_expo, alice)
    fake_expo.ticket_errors[phone.token] = "MessageRateExceeded"

    await push.send(UserScope(alice, fresh_database, http), push.TEST_NOTIFICATION)

    [device] = await _devices(fresh_database)
    [warning] = logs.events("push_not_delivered")
    assert (warning["device_id"], warning["error"], warning["source"]) == (
        str(device.id),
        "MessageRateExceeded",
        "ticket",
    )
    assert phone.token not in logs.stream.getvalue()
    assert push.TEST_NOTIFICATION.body not in logs.stream.getvalue()


@pytest.mark.parametrize(
    ("reachable", "outages"), [(False, []), (True, [429]), (True, [503])], ids=str
)
async def test_an_expo_that_did_not_take_the_request_raises_for_a_retry(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
    reachable: bool,
    outages: list[int],
) -> None:
    alice, _ = users
    await _phone(fresh_database, fake_expo, alice)
    fake_expo.reachable = reachable
    fake_expo.outages = outages

    with pytest.raises(expo.ExpoUnavailableError):
        await push.send(UserScope(alice, fresh_database, http), push.TEST_NOTIFICATION)

    assert len(await _devices(fresh_database)) == 1
    assert queued_jobs(fresh_url) == []


@pytest.mark.parametrize(("lose_answers", "outages"), [(True, []), (False, [500])], ids=str)
async def test_an_expo_that_may_have_taken_the_request_raises_for_no_retry(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
    lose_answers: bool,
    outages: list[int],
) -> None:
    alice, _ = users
    await _phone(fresh_database, fake_expo, alice)
    fake_expo.lose_answers = lose_answers
    fake_expo.outages = outages

    with pytest.raises(expo.ExpoNoAnswerError):
        await push.send(UserScope(alice, fresh_database, http), push.TEST_NOTIFICATION)

    assert len(await _devices(fresh_database)) == 1
    assert queued_jobs(fresh_url) == []


async def test_a_notification_goes_to_the_newest_devices_one_request_takes(
    fresh_database: Database,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
) -> None:
    alice, _ = users
    oldest = await _phone(fresh_database, fake_expo, alice)
    for _ in range(push.MAX_DEVICES):
        await _phone(fresh_database, fake_expo, alice)

    await push.send(UserScope(alice, fresh_database, http), push.TEST_NOTIFICATION)

    sent = [m["to"] for m in fake_expo.sent]
    assert len(sent) == push.MAX_DEVICES
    assert oldest.token not in sent


async def test_a_request_expo_refuses_raises_without_quoting_it(
    fresh_database: Database,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
) -> None:
    alice, _ = users
    await _phone(fresh_database, fake_expo, alice)
    fake_expo.outages = [400]

    with pytest.raises(expo.ExpoRefusedError, match=r"^HTTP 400: BUSY$"):
        await push.send(UserScope(alice, fresh_database, http), push.TEST_NOTIFICATION)


async def test_nothing_is_sent_to_a_user_without_devices(
    fresh_database: Database,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
) -> None:
    alice, _ = users

    await push.send(UserScope(alice, fresh_database, http), push.TEST_NOTIFICATION)

    assert fake_expo.sent == []


# Receipts.


async def _sent(database: Database, url: str, http: httpx2.AsyncClient, user_id: UUID) -> Receipts:
    """Send to the user's devices; the receipt IDs the job will check."""
    await push.send(UserScope(user_id, database, http), push.TEST_NOTIFICATION)
    [check] = queued_jobs(url, "check_push_receipts")
    return Receipts.model_validate(check.args["args"])


async def test_a_receipt_that_says_not_registered_deletes_the_token(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
) -> None:
    alice, _ = users
    gone = await _phone(fresh_database, fake_expo, alice)
    kept = await _phone(fresh_database, fake_expo, alice)
    receipts = await _sent(fresh_database, fresh_url, http, alice)
    fake_expo.receipt_errors[gone.token] = expo.DEVICE_NOT_REGISTERED

    await push.check_receipts(UserScope(alice, fresh_database, http), receipts)

    assert [d.expo_token for d in await _devices(fresh_database)] == [kept.token]


async def test_delivered_and_missing_receipts_change_nothing(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    alice, _ = users
    await _phone(fresh_database, fake_expo, alice)
    receipts = await _sent(fresh_database, fresh_url, http, alice)
    [device_id] = receipts.devices.values()
    receipts.devices["not-ready-yet"] = device_id

    await push.check_receipts(UserScope(alice, fresh_database, http), receipts)

    assert len(await _devices(fresh_database)) == 1
    assert logs.events("push_receipts_missing")[0]["missing"] == 1


async def test_a_receipt_check_keeps_a_token_registered_since(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
) -> None:
    # The app was reinstalled: the old token is dead, and the new one is fine.
    alice, _ = users
    phone = await _phone(fresh_database, fake_expo, alice)
    receipts = await _sent(fresh_database, fresh_url, http, alice)
    fake_expo.receipt_errors[phone.token] = expo.DEVICE_NOT_REGISTERED
    new_token = expo_token()
    await _register(fresh_database, alice, phone.session_id, new_token)

    await push.check_receipts(UserScope(alice, fresh_database, http), receipts)

    assert [d.expo_token for d in await _devices(fresh_database)] == [new_token]


async def test_a_receipt_check_raises_whenever_expo_did_not_answer(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    http: httpx2.AsyncClient,
    users: tuple[UUID, UUID],
) -> None:
    alice, _ = users
    await _phone(fresh_database, fake_expo, alice)
    receipts = await _sent(fresh_database, fresh_url, http, alice)
    fake_expo.outages = [502]

    # The job retries both: looking receipts up again changes nothing.
    with pytest.raises(expo.ExpoNoAnswerError):
        await push.check_receipts(UserScope(alice, fresh_database, http), receipts)


# The test push, through the worker.


async def test_a_test_push_is_queued_once_while_one_waits(
    fresh_database: Database, fresh_url: str, fake_expo: FakeExpo, users: tuple[UUID, UUID]
) -> None:
    alice, bob = users
    await _phone(fresh_database, fake_expo, alice)
    await _phone(fresh_database, fake_expo, alice)

    async with fresh_database.user_session(alice) as db:
        first = await push.send_test(db, alice)
    async with fresh_database.user_session(alice) as db:
        second = await push.send_test(db, alice)
    async with fresh_database.user_session(bob) as db:
        for_bob = await push.send_test(db, bob)

    assert (first, second, for_bob) == (2, 2, 0)
    assert [job.args for job in queued_jobs(fresh_url)] == [{"user_id": str(alice)}]


async def test_the_worker_sends_the_test_push_and_checks_its_receipts(
    fresh_database: Database, fresh_url: str, fake_expo: FakeExpo, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    phone = await _phone(fresh_database, fake_expo, alice)
    settings = make_settings(fresh_url)
    async with fresh_database.user_session(alice) as db:
        await push.send_test(db, alice)

    await run_until_idle(settings, fresh_database, fake_expo.transport())

    assert [m["to"] for m in fake_expo.sent] == [phone.token]
    [check] = queued_jobs(fresh_url)
    assert (check.task_name, check.status) == ("check_push_receipts", "todo")

    fake_expo.receipt_errors[phone.token] = expo.DEVICE_NOT_REGISTERED
    make_due(fresh_url)
    await run_until_idle(settings, fresh_database, fake_expo.transport())

    assert len(fake_expo.receipt_requests) == 1
    assert await _devices(fresh_database) == []
    assert queued_jobs(fresh_url) == []


async def test_the_test_push_is_retried_while_expo_is_down(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    alice, _ = users
    phone = await _phone(fresh_database, fake_expo, alice)
    settings = make_settings(fresh_url)
    fake_expo.outages = [503]
    async with fresh_database.user_session(alice) as db:
        await push.send_test(db, alice)

    await run_until_idle(settings, fresh_database, fake_expo.transport())
    [waiting] = queued_jobs(fresh_url)
    assert (waiting.task_name, waiting.args["attempt"]) == ("send_test_push", 1)
    make_due(fresh_url)
    await run_until_idle(settings, fresh_database, fake_expo.transport())

    assert [m["to"] for m in fake_expo.sent] == [phone.token]
    assert [e["error"] for e in logs.events("job_retrying")] == ["ExpoUnavailableError"]
    assert logs.events("job_failed") == []


async def test_a_test_push_whose_answer_was_lost_is_not_sent_again(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    alice, _ = users
    await _phone(fresh_database, fake_expo, alice)
    fake_expo.lose_answers = True
    async with fresh_database.user_session(alice) as db:
        await push.send_test(db, alice)

    await run_until_idle(make_settings(fresh_url), fresh_database, fake_expo.transport())

    assert len(fake_expo.sent) == 1
    [job] = queued_jobs(fresh_url)
    assert (job.task_name, job.status) == ("send_test_push", "failed")
    assert logs.events("job_retrying") == []
    assert [e["error"] for e in logs.events("job_failed")] == ["ExpoNoAnswerError"]


async def test_a_receipt_check_whose_answer_was_lost_runs_again(
    fresh_database: Database,
    fresh_url: str,
    fake_expo: FakeExpo,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    alice, _ = users
    await _phone(fresh_database, fake_expo, alice)
    settings = make_settings(fresh_url)
    async with fresh_database.user_session(alice) as db:
        await push.send_test(db, alice)
    await run_until_idle(settings, fresh_database, fake_expo.transport())
    [check] = queued_jobs(fresh_url)

    fake_expo.lose_answers = True
    make_due(fresh_url)
    await run_until_idle(settings, fresh_database, fake_expo.transport())

    [again] = queued_jobs(fresh_url)
    assert again.task_name == "check_push_receipts"
    assert again.args == {**check.args, "attempt": 1}
    assert [e["error"] for e in logs.events("job_retrying")] == ["ExpoNoAnswerError"]
