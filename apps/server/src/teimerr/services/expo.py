"""Expo's push API, the relay to Apple (APNs) and Google (FCM).

Every Teimerr server sends through Expo's public API, without credentials, to
tokens of the store app's Expo project. Two calls:

- `send` hands Expo messages and gets one ticket for each: a receipt ID to
  look up later, or an error at once.
- `receipts` looks receipt IDs up: whether Apple or Google took the message.
  Expo has them about 15 minutes after sending and keeps them for 24 hours.

A request that fails raises one of three errors, by what Expo may have done:

- `ExpoUnavailableError`: Expo didn't take it (no connection, 429, 503).
  Sending again duplicates nothing.
- `ExpoNoAnswerError`: Expo may have taken it, but no answer came (a timeout
  or a broken connection after sending, another 5xx). Sending again could
  deliver twice; looking receipts up again is safe.
- `ExpoRefusedError`: Expo refused it, or answered in a way this module
  doesn't know. Trying again won't help.

Expo's error messages quote the push token, so only its error codes
(`details.error`) leave this module.

Not Expo's Python SDK: it is synchronous (`requests`).
"""

from collections.abc import Sequence
from dataclasses import dataclass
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
    """Expo didn't take the request: no connection, 429 or 503. Worth trying again later."""


class ExpoNoAnswerError(Exception):
    """Expo may have taken the request, but no answer came."""


class ExpoRefusedError(Exception):
    """Expo refused the request itself, or answered in a way this module doesn't know."""


# Failures before the request left this process, and answers that say Expo
# didn't process it.
_NOT_SENT = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)
_NOT_TAKEN = {429, 503}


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
    """Hand the messages to Expo in one request; its ticket for each, in the same order.

    At most MAX_MESSAGES: a second request could fail after the first went
    through, and sending both again would deliver the first twice.
    """
    if len(messages) > MAX_MESSAGES:
        raise ValueError(f"Expo takes at most {MAX_MESSAGES} messages per request")
    payload = [
        {"to": m.to, "title": m.title, "body": m.body, "data": m.data, "sound": "default"}
        for m in messages
    ]
    tickets = _parse(_Tickets, await _post(http, SEND_URL, payload)).data
    if len(tickets) != len(messages):
        raise ExpoRefusedError(f"Expo sent {len(tickets)} tickets for {len(messages)} messages")
    results: list[Accepted | Failed] = []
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
    if len(receipt_ids) > MAX_RECEIPT_IDS:
        raise ValueError(f"Expo takes at most {MAX_RECEIPT_IDS} receipt IDs per request")
    answers = _parse(_Receipts, await _post(http, RECEIPTS_URL, {"ids": list(receipt_ids)})).data
    return {
        receipt_id: Failed(answer.details.error) if isinstance(answer, _Error) else None
        for receipt_id, answer in answers.items()
    }


async def _post(http: httpx2.AsyncClient, url: str, payload: object) -> bytes:
    try:
        response = await http.post(url, json=payload, headers={"Accept": "application/json"})
    except _NOT_SENT as error:
        raise ExpoUnavailableError(type(error).__name__) from error
    except httpx2.TransportError as error:
        raise ExpoNoAnswerError(type(error).__name__) from error
    if response.status_code in _NOT_TAKEN:
        raise ExpoUnavailableError(f"HTTP {response.status_code}")
    if response.status_code >= 500:
        raise ExpoNoAnswerError(f"HTTP {response.status_code}")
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
