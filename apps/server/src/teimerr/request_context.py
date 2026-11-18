"""Request IDs, the access log, and the last line of defence for unhandled errors.

`RequestContextMiddleware` wraps every HTTP request. It gives the request an ID
(the client's `X-Request-ID` if it is well-formed, otherwise a new UUIDv7),
binds it to the log context, returns it as a response header, and writes one
access log line. An exception that no handler caught is logged and reported
here, while the request ID is still bound, and turned into a 500 problem
response.
"""

import logging
import re
import time
import uuid

import sentry_sdk
import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from teimerr.errors import problem_response
from teimerr.request_id import REQUEST_ID_HEADER, request_id_bound

_REQUEST_ID_HEADER_KEY = REQUEST_ID_HEADER.lower().encode("latin-1")
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")

# Polled every few seconds by Docker, Kamal and uptime checks; logged at debug.
_PROBE_PATHS = frozenset({"/healthz", "/readyz"})

log = structlog.stdlib.get_logger(__name__)


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _incoming_request_id(scope) or str(uuid.uuid7())
        started = time.perf_counter()
        status: int | None = None

        async def send_with_request_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        with (
            request_id_bound(request_id),
            structlog.contextvars.bound_contextvars(request_id=request_id),
        ):
            try:
                await self.app(scope, receive, send_with_request_id)
            except Exception as error:
                log.exception("unhandled_error")
                sentry_sdk.capture_exception(error, tags={"request_id": request_id})
                if status is not None:
                    # The response has started, so the client can't get a
                    # problem body. Let the server close the connection.
                    raise
                await problem_response(500)(scope, receive, send_with_request_id)
            finally:
                _log_request(scope, status, started)


def _incoming_request_id(scope: Scope) -> str | None:
    for key, value in scope["headers"]:
        if key == _REQUEST_ID_HEADER_KEY:
            candidate = value.decode("latin-1")
            return candidate if _VALID_REQUEST_ID.fullmatch(candidate) else None
    return None


def _log_request(scope: Scope, status: int | None, started: float) -> None:
    path: str = scope["path"]
    log.log(
        logging.DEBUG if path in _PROBE_PATHS else logging.INFO,
        "request",
        method=scope["method"],
        # The path only: query strings can carry OAuth codes and other secrets.
        path=path,
        status=status,
        duration_ms=round((time.perf_counter() - started) * 1000, 1),
    )
