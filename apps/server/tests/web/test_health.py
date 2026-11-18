import pytest
from fastapi.testclient import TestClient

from support import UNREACHABLE_DATABASE_URL, LogCapture, make_settings
from teimerr.settings import Settings
from teimerr.web.app import create_app
from teimerr.web.errors import PROBLEM_MEDIA_TYPE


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


@pytest.mark.db
def test_readyz_says_to_migrate_when_the_roles_are_missing(
    settings: Settings, logs: LogCapture, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As on a fresh server where `teimerr migrate` never ran.
    monkeypatch.setattr("teimerr.db.database.APP_ROLE", "teimerr_role_that_does_not_exist")
    with TestClient(create_app(settings)) as client:
        response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["detail"] == "The database isn't set up yet: run `teimerr migrate`."
    assert logs.events("database_not_migrated")
    assert not logs.events("database_unreachable")


def test_readyz_does_not_blame_migrations_when_postgres_is_down(logs: LogCapture) -> None:
    with TestClient(create_app(make_settings(UNREACHABLE_DATABASE_URL))) as client:
        client.get("/readyz")

    assert logs.events("database_unreachable")
    assert not logs.events("database_not_migrated")
