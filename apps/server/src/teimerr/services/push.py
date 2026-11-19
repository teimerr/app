"""Push notifications to the user's phones, through Expo (`teimerr.services.expo`).

A phone registers its Expo push token for its device session:

- A session holds at most one token; registering another replaces it. The app
  registers on every start, because a token can change.
- A token belongs to one session. Registering it under another session moves
  it there, so a phone that signed out while offline and then signed in to a
  second account stops getting the first account's notifications. The move
  crosses users, so registration runs as teimerr_system (decision 0025).
- Signing a session out deletes its token (`teimerr.services.sessions`). An
  expired session's token goes when housekeeping deletes the session.

Sending is a user job. It sends to the devices whose sessions are active
(the newest 100, what one request to Expo takes), outside any transaction. A
token Expo reports as no longer registered is deleted: from its ticket at
once, or from its receipt 15 minutes later (`check_push_receipts`).

Sending runs again after a growing wait only when Expo didn't take the
request (no connection, 429, 503). When it may have, sending again could
reach every device twice, so the job fails and is reported, as it is for an
error on one message's ticket, which is logged. The receipt check only reads,
so it runs again for either.

A notification carries at most a task title and an ID; the app fetches the
rest. Logs hold device and receipt IDs, never tokens or notification text.
"""

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from uuid import UUID

import structlog
from pydantic import BaseModel
from sqlalchemy import Select, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.database import rows_affected
from teimerr.db.models import DeviceSession, PushDevice
from teimerr.jobs import Retry, UserScope, user_job
from teimerr.services import expo

# What `expo-notifications` hands the app: ExponentPushToken[…] or ExpoPushToken[…].
TOKEN_PATTERN = r"^Expo(nent)?PushToken\[[^\[\]\s]{1,200}\]$"  # noqa: S105 - a format, not a token
# Expo has a ticket's receipt about this long after sending.
RECEIPT_DELAY = timedelta(minutes=15)
# The most devices of one user a notification goes to: one request to Expo.
MAX_DEVICES = expo.MAX_MESSAGES
# Waits of 4 s, 16 s, 1 min, 4 min and 17 min: Expo keeps receipts for 24 hours.
_SEND_RETRY = Retry(on=(expo.ExpoUnavailableError,), retries=5, backoff=4)
_RECEIPTS_RETRY = Retry(
    on=(expo.ExpoUnavailableError, expo.ExpoNoAnswerError), retries=5, backoff=4
)

log = structlog.stdlib.get_logger(__name__)


class Refusal(StrEnum):
    """Why a token wasn't registered. The values are shown to the person."""

    WEB_SESSION = "Notifications need the iOS or Android app."
    SESSION_ENDED = "This session was signed out."


class RegistrationRefusedError(Exception):
    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.name)
        self.refusal = refusal


@dataclass(frozen=True, slots=True)
class Notification:
    """What a notification shows. `data` reaches the app: IDs only."""

    title: str
    body: str
    data: dict[str, str]


TEST_NOTIFICATION = Notification(
    title="Teimerr", body="Notifications work on this device.", data={"kind": "test"}
)


async def register(db: AsyncSession, *, user_id: UUID, session_id: UUID, token: str) -> None:
    """Store the session's push token. teimerr_system only: the token may move
    here from another user's session."""
    # Locked, so two registrations of one session take turns, and a sign-out
    # that commits first is seen.
    client = await db.scalar(
        select(DeviceSession.client)
        .where(
            DeviceSession.id == session_id,
            DeviceSession.user_id == user_id,
            DeviceSession.active(),
        )
        .with_for_update()
    )
    if client is None:
        raise RegistrationRefusedError(Refusal.SESSION_ENDED)
    if client == "web":
        raise RegistrationRefusedError(Refusal.WEB_SESSION)
    current = await db.scalar(
        select(PushDevice.expo_token).where(PushDevice.session_id == session_id)
    )
    if current == token:
        return
    holder = await db.scalar(select(PushDevice.session_id).where(PushDevice.expo_token == token))
    # The session's old token goes, and its new one gets a new row: a receipt
    # check still due for the old token deletes by row ID.
    await db.execute(delete(PushDevice).where(PushDevice.session_id == session_id))
    new = insert(PushDevice).values(
        user_id=user_id, session_id=session_id, platform=client, expo_token=token
    )
    # Another session holds the token: it moves here. Also when that session
    # registered it a moment ago, still uncommitted: Postgres waits for it.
    await db.execute(
        new.on_conflict_do_update(
            index_elements=[PushDevice.expo_token],
            set_={
                "user_id": new.excluded.user_id,
                "session_id": new.excluded.session_id,
                "platform": new.excluded.platform,
                "created_at": func.now(),
            },
        )
    )
    log.info(
        "push_token_registered",
        session_id=session_id,
        replaced=current is not None,
        moved=holder is not None,
    )


async def remove(db: AsyncSession, session_id: UUID) -> None:
    """Stop sending to the session's device. Works as either role."""
    if await rows_affected(db, delete(PushDevice).where(PushDevice.session_id == session_id)):
        log.info("push_token_removed", session_id=session_id)


async def send_test(db: AsyncSession, user_id: UUID) -> int:
    """Queue a test notification to the user's devices; how many get it.

    Coalesced: taps while one waits to be sent send nothing more.
    """
    devices = await db.scalar(select(func.count()).select_from(_active_devices().subquery()))
    if devices:
        await send_test_push.defer(db, user_id, coalesce=True)
    return devices or 0


async def send(user: UserScope, notification: Notification) -> None:
    """Send to each of the user's devices whose session is active.

    For user jobs. Raises ExpoUnavailableError for the job to try again later.
    """
    async with user.session() as db:
        devices = (await db.execute(_active_devices())).all()
    if not devices:
        return
    messages = [
        expo.Message(
            to=token, title=notification.title, body=notification.body, data=notification.data
        )
        for _, token in devices
    ]
    tickets = await expo.send(user.http, messages)
    accepted: dict[str, UUID] = {}
    failed: list[tuple[UUID, str]] = []
    for (device_id, _), ticket in zip(devices, tickets, strict=True):
        match ticket:
            case expo.Accepted(receipt_id):
                accepted[receipt_id] = device_id
            case expo.Failed(error):
                failed.append((device_id, error))
    async with user.session() as db:
        await _not_delivered(db, failed, source="ticket")
        if accepted:
            await check_push_receipts.defer(
                db, user.user_id, Receipts(devices=accepted), delay=RECEIPT_DELAY
            )
    log.info("push_sent", devices=len(devices), accepted=len(accepted), failed=len(failed))


class Receipts(BaseModel):
    """The device each receipt ID is for."""

    devices: dict[str, UUID]


async def check_receipts(user: UserScope, receipts: Receipts) -> None:
    """Delete the tokens whose receipts say they no longer reach a device.

    For user jobs. Raises ExpoUnavailableError or ExpoNoAnswerError for the job
    to try again later.
    """
    found = await expo.receipts(user.http, list(receipts.devices))
    failed = [
        (receipts.devices[receipt_id], answer.error)
        for receipt_id, answer in found.items()
        if answer is not None and receipt_id in receipts.devices
    ]
    if failed:
        async with user.session() as db:
            await _not_delivered(db, failed, source="receipt")
    if missing := len(receipts.devices.keys() - found.keys()):
        log.info("push_receipts_missing", missing=missing)


@user_job("send_test_push", retry=_SEND_RETRY)
async def send_test_push(user: UserScope) -> None:
    await send(user, TEST_NOTIFICATION)


@user_job("check_push_receipts", args=Receipts, retry=_RECEIPTS_RETRY)
async def check_push_receipts(user: UserScope, receipts: Receipts) -> None:
    await check_receipts(user, receipts)


def _active_devices() -> Select[UUID, str]:
    """The devices of the session's user whose sessions are active, newest first."""
    return (
        select(PushDevice.id, PushDevice.expo_token)
        .join(DeviceSession, DeviceSession.id == PushDevice.session_id)
        .where(DeviceSession.active())
        .order_by(PushDevice.id.desc())
        .limit(MAX_DEVICES)
    )


async def _not_delivered(db: AsyncSession, failed: list[tuple[UUID, str]], *, source: str) -> None:
    gone = [device_id for device_id, error in failed if error == expo.DEVICE_NOT_REGISTERED]
    if gone:
        await db.execute(delete(PushDevice).where(PushDevice.id.in_(gone)))
        log.info("push_tokens_expired", devices=gone, source=source)
    for device_id, error in failed:
        if error != expo.DEVICE_NOT_REGISTERED:
            log.warning("push_not_delivered", device_id=device_id, error=error, source=source)
