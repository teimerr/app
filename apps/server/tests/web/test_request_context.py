"""Request IDs and the access log."""

import uuid

import pytest
from fastapi.testclient import TestClient

from support import LogCapture
from teimerr.observability.logs import configure_logging
from teimerr.observability.redaction import REMOVED_MESSAGE
from teimerr.web.request_id import REQUEST_ID_HEADER


def test_each_request_writes_one_access_line_with_its_id(
    client: TestClient, logs: LogCapture
) -> None:
    response = client.get("/api/server-info?code=oauth-secret")

    [line] = logs.events("request")
    assert line["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert line["method"] == "GET"
    assert line["path"] == "/api/server-info"
    assert line["status"] == 200
    assert line["level"] == "info"
    assert isinstance(line["duration_ms"], float)
    assert line["timestamp"].endswith("Z")
    # Query strings can carry OAuth codes; the access log leaves them out.
    assert "oauth-secret" not in logs.stream.getvalue()


def test_every_request_gets_a_new_uuidv7(client: TestClient) -> None:
    first, second = (client.get("/healthz") for _ in range(2))

    assert uuid.UUID(first.headers[REQUEST_ID_HEADER]).version == 7
    assert first.headers[REQUEST_ID_HEADER] != second.headers[REQUEST_ID_HEADER]


def test_a_client_request_id_is_logged_but_never_becomes_the_request_id(
    client: TestClient, logs: LogCapture
) -> None:
    responses = [
        client.get("/api/server-info", headers={REQUEST_ID_HEADER: "app-3f2a.17"}) for _ in range(2)
    ]

    lines = logs.events("request")
    assert [line["client_request_id"] for line in lines] == ["app-3f2a.17", "app-3f2a.17"]
    assert [line["request_id"] for line in lines] == [
        response.headers[REQUEST_ID_HEADER] for response in responses
    ]
    assert lines[0]["request_id"] != lines[1]["request_id"]


def test_a_malformed_client_request_id_is_not_logged(client: TestClient, logs: LogCapture) -> None:
    for malformed in ["has spaces", "x" * 129, ""]:
        client.get("/api/server-info", headers={REQUEST_ID_HEADER: malformed})

    assert all("client_request_id" not in line for line in logs.events("request"))


def test_health_probes_stay_out_of_the_info_log(client: TestClient, logs: LogCapture) -> None:
    client.get("/healthz")

    assert logs.events("request") == []


def test_unhandled_error_is_logged_with_traceback_and_request_id(
    test_routes_client: TestClient, logs: LogCapture
) -> None:
    response = test_routes_client.get("/api/v1/test/crash")

    [error] = logs.events("unhandled_error")
    assert error["level"] == "error"
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert "RuntimeError: boom" in error["exception"]
    [line] = logs.events("request")
    assert line["status"] == 500


@pytest.mark.db
def test_database_errors_are_logged_without_the_row(
    test_routes_client: TestClient, logs: LogCapture
) -> None:
    test_routes_client.post("/api/v1/test/database-crash", json={"email": "ada@example.org"})

    [error] = logs.events("unhandled_error")
    assert "psycopg.errors.UniqueViolation: " + REMOVED_MESSAGE in error["exception"]
    assert "sqlalchemy.exc.IntegrityError: " + REMOVED_MESSAGE in error["exception"]
    assert "ada@example.org" not in logs.stream.getvalue()


def test_invalid_responses_are_logged_without_their_content(
    test_routes_client: TestClient, logs: LogCapture
) -> None:
    response = test_routes_client.get("/api/v1/test/invalid-response")

    assert response.status_code == 500
    [error] = logs.events("unhandled_error")
    assert "ResponseValidationError: " + REMOVED_MESSAGE in error["exception"]
    assert "dentist" not in logs.stream.getvalue()


def test_the_console_format_redacts_too(test_routes_client: TestClient, logs: LogCapture) -> None:
    configure_logging("INFO", "console", stream=logs.stream)

    test_routes_client.get("/api/v1/test/invalid-response")

    output = logs.stream.getvalue()
    assert REMOVED_MESSAGE in output
    assert "dentist" not in output
