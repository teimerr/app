"""Expo's push API, the relay to Apple (APNs) and Google (FCM).

Every Teimerr server sends through Expo's public API, without credentials, to
tokens of the store app's Expo project. Two calls:

- `send` hands Expo messages and gets one ticket for each: a receipt ID to
  look up later, or an error at once.
- `receipts` looks receipt IDs up: whether Apple or Google took the message.
  Expo has them about 15 minutes after sending and keeps them for 24 hours.

Expo's error messages quote the push token, so only its error codes
(`details.error`) leave this module.

Not Expo's Python SDK: it is synchronous (`requests`).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import batched
from typing import Annotated, Any, Literal

import httpx2
from pydantic import BaseModel, Field, ValidationError

SEND_URL = "https://exp.host/--/api/v2/push/send"
RECEIPTS_URL = "https://exp.host/--/api/v2/push/getReceipts"
# The most messages, and receipt IDs, Expo takes in one request.
MAX_MESSAGES = 100
MAX_RECEIPT_IDS = 1000

# The error code for a token that no longer reaches a device: the app was
# uninstalled, or its token changed. Tokens with it are deleted.
DEVICE_NOT_REGISTERED = "DeviceNotRegistered"


class ExpoUnavailableError(Exception):
    """Expo didn't answer, or answered 429 or 5xx. Worth trying again later."""


class ExpoRefusedError(Exception):
    """Expo refused the request itself, or answered in a way this module doesn't know."""


@dataclass(frozen=True, slots=True)
class Message:
    """One notification for one device. `data` reaches the app, not the screen."""

    to: str
    title: str
    body: str
    data: dict[str, str]


@dataclass(frozen=True, slots=True)
class Accepted:
    """Expo took the message; its receipt tells later whether it was delivered."""

    receipt_id: str


@dataclass(frozen=True, slots=True)
class Failed:
    """The message wasn't delivered. `error` is Expo's code, such as DeviceNotRegistered."""

    error: str


class _Details(BaseModel):
    error: str = "unknown"


class _Ok(BaseModel):
    status: Literal["ok"]
    id: str | None = None  # receipts have none


class _Error(BaseModel):
    status: Literal["error"]
    details: _Details = Field(default_factory=_Details)


type _Answer = Annotated[_Ok | _Error, Field(discriminator="status")]


class _Tickets(BaseModel):
    data: list[_Answer]


class _Receipts(BaseModel):
    data: dict[str, _Answer]


class _Errors(BaseModel):
    errors: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])


async def send(http: httpx2.AsyncClient, messages: Sequence[Message]) -> list[Accepted | Failed]:
    """Hand the messages to Expo; its ticket for each, in the same order."""
    results: list[Accepted | Failed] = []
    for chunk in batched(messages, MAX_MESSAGES, strict=False):
        payload = [
            {"to": m.to, "title": m.title, "body": m.body, "data": m.data, "sound": "default"}
            for m in chunk
        ]
        tickets = _parse(_Tickets, await _post(http, SEND_URL, payload)).data
        if len(tickets) != len(chunk):
            raise ExpoRefusedError(f"Expo sent {len(tickets)} tickets for {len(chunk)} messages")
        for ticket in tickets:
            match ticket:
                case _Ok(id=str(receipt_id)):
                    results.append(Accepted(receipt_id))
                case _Ok():
                    raise ExpoRefusedError("Expo sent a ticket without an ID")
                case _Error(details=details):
                    results.append(Failed(details.error))
    return results


async def receipts(
    http: httpx2.AsyncClient, receipt_ids: Sequence[str]
) -> dict[str, Failed | None]:
    """The receipts Expo has: None where the message was delivered.

    A receipt ID missing from the result isn't ready yet or has expired.
    """
    found: dict[str, Failed | None] = {}
    for chunk in batched(receipt_ids, MAX_RECEIPT_IDS, strict=False):
        answers = _parse(_Receipts, await _post(http, RECEIPTS_URL, {"ids": list(chunk)})).data
        for receipt_id, answer in answers.items():
            found[receipt_id] = Failed(answer.details.error) if isinstance(answer, _Error) else None
    return found


async def _post(http: httpx2.AsyncClient, url: str, payload: object) -> bytes:
    try:
        response = await http.post(url, json=payload, headers={"Accept": "application/json"})
    except httpx2.TransportError as error:
        raise ExpoUnavailableError(type(error).__name__) from error
    if response.status_code == 429 or response.status_code >= 500:
        raise ExpoUnavailableError(f"HTTP {response.status_code}")
    if response.status_code != 200:
        codes = [str(e.get("code")) for e in _parse_or(_Errors(), _Errors, response.content).errors]
        raise ExpoRefusedError(f"HTTP {response.status_code}: {', '.join(codes) or 'no code'}")
    return response.content


def _parse[M: BaseModel](model: type[M], content: bytes) -> M:
    try:
        return model.model_validate_json(content)
    except ValidationError:
        # Not chained: the validation error quotes the answer, tokens included.
        raise ExpoRefusedError(f"Expo's answer isn't a valid {model.__name__}") from None


def _parse_or[M: BaseModel](default: M, model: type[M], content: bytes) -> M:
    try:
        return model.model_validate_json(content)
    except ValidationError:
        return default
