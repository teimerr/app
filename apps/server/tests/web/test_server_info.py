import pytest
from fastapi.testclient import TestClient

from support import make_settings
from teimerr import SERVER_VERSION
from teimerr.web.app import create_app


@pytest.mark.usefixtures("no_login_providers")
def test_server_info_describes_the_server(client: TestClient) -> None:
    response = client.get("/api/server-info")

    assert response.status_code == 200
    assert response.json() == {
        "version": SERVER_VERSION,
        "api_versions": ["v1"],
        "features": [],
        "min_app_version": "0.0.0",
        "app_error_reporting": None,
        "login_methods": [],
        "signup_mode": "invite",
    }


def test_server_info_hands_the_app_its_error_reporting_address(
    migrated_database_url: str,
) -> None:
    dsn = "https://public@o1.ingest.de.sentry.io/2"
    settings = make_settings(
        migrated_database_url, app_sentry_dsn=dsn, sentry_environment="staging"
    )
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/api/server-info")

    assert response.json()["app_error_reporting"] == {"sentry_dsn": dsn, "environment": "staging"}
