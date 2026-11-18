"""Request IDs and the access log."""

import uuid

import pytest
from fastapi.testclient import TestClient

from conftest import LogCapture
from teimerr.request_id import REQUEST_ID_HEADER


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


def test_a_new_request_id_is_a_uuidv7(client: TestClient) -> None:
    response = client.get("/healthz")

    assert uuid.UUID(response.headers[REQUEST_ID_HEADER]).version == 7


def test_a_well_formed_client_request_id_is_kept(client: TestClient, logs: LogCapture) -> None:
    response = client.get("/api/server-info", headers={REQUEST_ID_HEADER: "app-3f2a.17"})

    assert response.headers[REQUEST_ID_HEADER] == "app-3f2a.17"
    assert logs.events("request")[0]["request_id"] == "app-3f2a.17"


def test_a_malformed_client_request_id_is_replaced(client: TestClient) -> None:
    for malformed in ["has spaces", "x" * 129, ""]:
        response = client.get("/healthz", headers={REQUEST_ID_HEADER: malformed})

        assert uuid.UUID(response.headers[REQUEST_ID_HEADER]).version == 7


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
def test_sql_parameters_stay_out_of_the_error_log(
    test_routes_client: TestClient, logs: LogCapture
) -> None:
    test_routes_client.post("/api/v1/test/database-crash", json={"email": "ada@example.org"})

    [error] = logs.events("unhandled_error")
    assert "IntegrityError" in error["exception"]
    assert "SQL parameters hidden" in error["exception"]
