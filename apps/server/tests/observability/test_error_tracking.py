"""Error tracking reports unhandled exceptions, and nothing that carries user data."""

import json
from collections.abc import Generator
from typing import Any, override

import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport

from support import make_settings
from teimerr.observability.error_tracking import init_error_tracking
from teimerr.observability.redaction import REMOVED_MESSAGE
from teimerr.web.request_id import REQUEST_ID_HEADER

TEST_DSN = "https://public@sentry.example/1"


class CapturingTransport(Transport):
    """Keeps each event as the JSON that would be sent."""

    def __init__(self, options: dict[str, Any] | None = None) -> None:
        super().__init__(options)
        self.events: list[dict[str, Any]] = []

    @override
    def capture_envelope(self, envelope: Envelope) -> None:
        event = envelope.get_event()
        if event is not None:
            self.events.append(json.loads(json.dumps(event)))


@pytest.fixture
def sentry_events(database_url: str) -> Generator[list[dict[str, Any]]]:
    settings = make_settings(database_url, sentry_dsn=TEST_DSN)
    init_error_tracking(settings, transport=CapturingTransport)
    transport = sentry_sdk.get_client().transport
    assert isinstance(transport, CapturingTransport)
    yield transport.events
    sentry_sdk.get_global_scope().set_client(None)


def test_off_without_a_dsn(database_url: str) -> None:
    init_error_tracking(make_settings(database_url))

    assert not sentry_sdk.get_client().is_active()


def test_unhandled_error_is_reported_once_with_its_request_id(
    test_routes_client: TestClient, sentry_events: list[dict[str, Any]]
) -> None:
    response = test_routes_client.get(
        "/api/v1/test/crash?code=oauth-secret",
        headers={"Authorization": "Bearer token-123", "Cookie": "session=cookie-456"},
    )

    [event] = sentry_events
    assert event["tags"]["request_id"] == response.headers[REQUEST_ID_HEADER]
    [exception] = event["exception"]["values"]
    assert exception["type"] == "RuntimeError"
    assert exception["value"] == "boom"

    request = event["request"]
    assert "query_string" not in request
    assert "cookies" not in request
    assert set(request["headers"]) <= {"accept", "user-agent", "x-request-id"}
    frames = exception["stacktrace"]["frames"]
    assert frames
    assert all("vars" not in frame for frame in frames)
    assert not event.get("breadcrumbs", {}).get("values")
    sent = json.dumps(event)
    for secret in ["oauth-secret", "token-123", "cookie-456"]:
        assert secret not in sent


@pytest.mark.db
def test_database_error_messages_are_removed(
    test_routes_client: TestClient, sentry_events: list[dict[str, Any]]
) -> None:
    test_routes_client.post("/api/v1/test/database-crash", json={"email": "ada@example.org"})

    [event] = sentry_events
    values = event["exception"]["values"]
    assert {value["type"] for value in values} == {"UniqueViolation", "IntegrityError"}
    assert all(value["value"] == REMOVED_MESSAGE for value in values)
    assert "ada@example.org" not in json.dumps(event)


def test_invalid_response_content_is_removed(
    test_routes_client: TestClient, sentry_events: list[dict[str, Any]]
) -> None:
    test_routes_client.get("/api/v1/test/invalid-response")

    [event] = sentry_events
    [value] = event["exception"]["values"]
    assert value["type"] == "ResponseValidationError"
    assert value["value"] == REMOVED_MESSAGE
    assert "dentist" not in json.dumps(event)


def test_handled_errors_are_not_reported(
    test_routes_client: TestClient, sentry_events: list[dict[str, Any]]
) -> None:
    for path in ["/api/v1/nothing-here", "/api/v1/test/conflict", "/api/v1/test/unavailable"]:
        assert test_routes_client.get(path).status_code >= 400

    assert sentry_events == []
