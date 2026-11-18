from fastapi.testclient import TestClient

from support import make_settings
from teimerr.web.app import create_app


def test_server_info_describes_the_server(client: TestClient) -> None:
    response = client.get("/api/server-info")

    assert response.status_code == 200
    assert response.json() == {
        "version": "0.0.0",
        "api_versions": ["v1"],
        "features": [],
        "min_app_version": "0.0.0",
        "app_error_reporting": None,
    }


def test_server_info_hands_the_app_its_error_reporting_address(database_url: str) -> None:
    dsn = "https://public@o1.ingest.de.sentry.io/2"
    app = create_app(make_settings(database_url, app_sentry_dsn=dsn, sentry_environment="staging"))
    with TestClient(app) as client:
        response = client.get("/api/server-info")

    assert response.json()["app_error_reporting"] == {"sentry_dsn": dsn, "environment": "staging"}
