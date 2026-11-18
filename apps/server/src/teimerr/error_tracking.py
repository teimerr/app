"""Optional error tracking with Sentry, or any service that accepts its SDK.

Off unless SENTRY_DSN is set. Only unhandled exceptions are reported, by
`RequestContextMiddleware`, tagged with the request ID so the server's own logs
fill in the rest. Reports leave out everything that could carry user content:
request bodies, query strings, cookies and most headers, local variables,
breadcrumbs, log records, and the messages of exceptions from libraries that
put row or input values into them.
"""

from importlib.metadata import version
from typing import cast

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration
from sentry_sdk.transport import Transport
from sentry_sdk.types import Event, Hint

from teimerr.settings import Settings

# Request headers that can't identify a user or carry a credential.
_KEPT_HEADERS = frozenset(
    {"accept", "content-length", "content-type", "user-agent", "x-request-id"}
)

# Exceptions from these modules put values into their messages: SQL errors
# quote the conflicting row ("Key (email)=(…) already exists"), pydantic quotes
# the invalid input.
_DATA_BEARING_MODULES = ("psycopg", "sqlalchemy", "pydantic_core", "pydantic")
REMOVED_MESSAGE = "[removed: this library's messages can contain user data]"


def init_error_tracking(settings: Settings, *, transport: type[Transport] | None = None) -> None:
    if settings.sentry_dsn is None:
        return
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        release=f"teimerr-server@{version('teimerr-server')}",
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_headers": {"request": {"mode": "allowlist", "terms": sorted(_KEPT_HEADERS)}},
            "http_bodies": [],
            "url_query_params": {"mode": "off"},
            "database_query_data": False,
            "stack_frame_variables": False,
            "gen_ai": {"inputs": False, "outputs": False},
            "queues": False,
        },
        max_breadcrumbs=0,
        # Errors only, no performance tracing.
        traces_sample_rate=None,
        auto_enabling_integrations=False,
        integrations=[
            # Give each request its own scope and attach method and URL.
            StarletteIntegration(),
            FastApiIntegration(),
            # No log records as events or breadcrumbs.
            LoggingIntegration(level=None, event_level=None),
        ],
        # Also removes what data_collection only masks, and library messages.
        before_send=scrub_event,
        transport=transport,
    )


def scrub_event(event: Event, _hint: Hint) -> Event:
    request = event.get("request")
    if request is not None:
        for key in ("query_string", "data", "cookies", "env"):
            request.pop(key, None)
        headers = request.get("headers")
        if isinstance(headers, dict):
            request["headers"] = {
                key: value
                for key, value in cast(dict[str, str], headers).items()
                if key.lower() in _KEPT_HEADERS
            }

    exception = event.get("exception")
    if exception is not None:
        for value in exception["values"]:
            module: str = value.get("module") or ""
            if module.split(".")[0] in _DATA_BEARING_MODULES:
                value["value"] = REMOVED_MESSAGE
    return event
