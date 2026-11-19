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

Sending is a user job. It sends to the devices whose sessions are active, in
one request to Expo, outside any transaction. A token Expo reports as no
longer registered is deleted: from its ticket at once, or from its receipt
15 minutes later (`check_push_receipts`). When Expo is unreachable or busy,
the job runs again after a growing wait. Other errors are only logged: they
concern one message, and sending again could reach the other devices twice.

A notification carries at most a task title and an ID; the app fetches the
rest. Logs hold device and receipt IDs, never tokens or notification text.
"""

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from uuid import UUID

import structlog
from pydantic import BaseModel
from sqlalchemy import delete, func, select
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
# Waits of 4 s, 16 s, 1 min, 4 min and 17 min: Expo keeps receipts for 24 hours.
_EXPO_RETRY = Retry(on=(expo.ExpoUnavailableError,), retries=5, backoff=4)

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
    # Locked, so two registrations of one session take turns.
    client = await db.scalar(
        select(DeviceSession.client)
        .where(DeviceSession.id == session_id, DeviceSession.user_id == user_id)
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
    moved = await rows_affected(
        db,
        delete(PushDevice).where(
            PushDevice.expo_token == token, PushDevice.session_id != session_id
        ),
    )
    # A new row, not an update: a receipt check still due for the old token
    # deletes by row ID, and must not delete this one.
    await db.execute(delete(PushDevice).where(PushDevice.session_id == session_id))
    await db.execute(
        insert(PushDevice)
        .values(user_id=user_id, session_id=session_id, platform=client, expo_token=token)
        # Another session took the token at this very moment: it keeps it.
        .on_conflict_do_nothing()
    )
    log.info(
        "push_token_registered", session_id=session_id, replaced=current is not None, moved=moved
    )


async def remove(db: AsyncSession, session_id: UUID) -> None:
    """Stop sending to the session's device. Works as either role."""
    if await rows_affected(db, delete(PushDevice).where(PushDevice.session_id == session_id)):
        log.info("push_token_removed", session_id=session_id)


async def send_test(db: AsyncSession, user_id: UUID) -> int:
    """Queue a test notification to the user's devices; how many get it.

    Coalesced: taps while one waits to be sent send nothing more.
    """
    devices = await db.scalar(
        select(func.count())
        .select_from(PushDevice)
        .join(DeviceSession, DeviceSession.id == PushDevice.session_id)
        .where(DeviceSession.active())
    )
    if devices:
        await send_test_push.defer(db, user_id, coalesce=True)
    return devices or 0


async def send(user: UserScope, notification: Notification) -> None:
    """Send to each of the user's devices whose session is active.

    For user jobs. Raises ExpoUnavailableError for the job to try again later.
    """
    async with user.session() as db:
        devices = (
            await db.execute(
                select(PushDevice.id, PushDevice.expo_token)
                .join(DeviceSession, DeviceSession.id == PushDevice.session_id)
                .where(DeviceSession.active())
                .order_by(PushDevice.id)
            )
        ).all()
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

    For user jobs. Raises ExpoUnavailableError for the job to try again later.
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


@user_job("send_test_push", retry=_EXPO_RETRY)
async def send_test_push(user: UserScope) -> None:
    await send(user, TEST_NOTIFICATION)


@user_job("check_push_receipts", args=Receipts, retry=_EXPO_RETRY)
async def check_push_receipts(user: UserScope, receipts: Receipts) -> None:
    await check_receipts(user, receipts)


async def _not_delivered(db: AsyncSession, failed: list[tuple[UUID, str]], *, source: str) -> None:
    for device_id, error in failed:
        if error == expo.DEVICE_NOT_REGISTERED:
            await db.execute(delete(PushDevice).where(PushDevice.id == device_id))
            log.info("push_token_expired", device_id=device_id, source=source)
        else:
            log.warning("push_not_delivered", device_id=device_id, error=error, source=source)
