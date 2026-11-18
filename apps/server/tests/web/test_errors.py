"""Every error response is a problem+json object (RFC 9457)."""

import pytest
from fastapi.testclient import TestClient

from teimerr.web.errors import PROBLEM_MEDIA_TYPE, ApiError
from teimerr.web.request_id import REQUEST_ID_HEADER


def test_unknown_path_is_a_404_problem(client: TestClient) -> None:
    response = client.get("/api/v1/nothing-here")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "request_id": response.headers[REQUEST_ID_HEADER],
    }


def test_wrong_method_is_a_405_problem_that_keeps_the_allow_header(client: TestClient) -> None:
    response = client.delete("/healthz")

    assert response.status_code == 405
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.headers["allow"] == "GET"
    assert response.json()["title"] == "Method Not Allowed"


def test_invalid_body_is_a_422_problem_that_names_the_fields(
    test_routes_client: TestClient,
) -> None:
    response = test_routes_client.post(
        "/api/v1/test/things", json={"title": "Call the dentist", "minutes": "soon"}
    )

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    problem = response.json()
    assert problem["title"] == "Unprocessable Content"
    assert problem["detail"] == "The request is invalid."
    assert [(e["loc"], e["type"]) for e in problem["errors"]] == [
        (["body", "minutes"], "int_parsing")
    ]
    # The submitted values aren't echoed back.
    assert "soon" not in response.text
    assert "dentist" not in response.text


def test_api_error_becomes_a_problem(test_routes_client: TestClient) -> None:
    response = test_routes_client.get("/api/v1/test/conflict")

    assert response.status_code == 409
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.json() == {
        "type": "about:blank",
        "title": "Conflict",
        "status": 409,
        "detail": "That task is already done.",
        "request_id": response.headers[REQUEST_ID_HEADER],
    }


def test_unhandled_error_is_a_500_problem_that_reveals_nothing(
    test_routes_client: TestClient,
) -> None:
    response = test_routes_client.get("/api/v1/test/crash")

    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.json() == {
        "type": "about:blank",
        "title": "Internal Server Error",
        "status": 500,
        "request_id": response.headers[REQUEST_ID_HEADER],
    }


@pytest.mark.parametrize("status", [200, 302, 499, 600])
def test_api_error_needs_a_standard_error_status(status: int) -> None:
    with pytest.raises(ValueError, match="status"):
        ApiError(status)
