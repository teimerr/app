import pytest
from fastapi.testclient import TestClient

from conftest import UNREACHABLE_DATABASE_URL, make_settings
from teimerr.app import create_app
from teimerr.errors import PROBLEM_MEDIA_TYPE


def test_healthz_reports_ok(client: TestClient) -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.db
def test_readyz_reports_ok_when_the_database_answers(client: TestClient) -> None:
    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz_is_a_503_problem_when_the_database_is_unreachable() -> None:
    app = create_app(make_settings(UNREACHABLE_DATABASE_URL))
    with TestClient(app) as client:
        response = client.get("/readyz")

    assert response.status_code == 503
    assert response.headers["content-type"] == PROBLEM_MEDIA_TYPE
    assert response.json()["detail"] == "The database is unreachable."


def test_openapi_spec_is_served_under_api(client: TestClient) -> None:
    response = client.get("/api/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Teimerr"
