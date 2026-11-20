"""The web app's build, served at / (WEB_APP_DIR), around the server's own paths."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from support import TEST_BASE_URL, make_settings
from teimerr.web.app import create_app

pytestmark = pytest.mark.db

INDEX = "<!doctype html><title>Teimerr</title><script src='/_expo/static/js/web/entry-1a2b.js'>"
BUNDLE = "console.log('teimerr')"


@pytest.fixture
def build(tmp_path: Path) -> Path:
    (tmp_path / "index.html").write_text(INDEX)
    bundle = tmp_path / "_expo" / "static" / "js" / "web" / "entry-1a2b.js"
    bundle.parent.mkdir(parents=True)
    bundle.write_text(BUNDLE)
    (tmp_path / "favicon.ico").write_bytes(b"\x00\x00\x01\x00")
    (tmp_path / "assets").mkdir()
    return tmp_path


@pytest.fixture
def web(migrated_database_url: str, build: Path) -> Generator[TestClient]:
    settings = make_settings(migrated_database_url, web_app_dir=build)
    with TestClient(create_app(settings), base_url=TEST_BASE_URL) as client:
        yield client


@pytest.mark.parametrize("path", ["/", "/tasks", "/setup", "/invite", "/auth", "/a/b/c", "/assets"])
def test_every_screen_gets_the_app(web: TestClient, path: str) -> None:
    response = web.get(path, params={"code": "ABCDE"})

    assert response.status_code == 200
    assert response.text == INDEX
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"


def test_the_app_s_files_are_served_and_bundles_cached_for_good(web: TestClient) -> None:
    bundle = web.get("/_expo/static/js/web/entry-1a2b.js")
    icon = web.get("/favicon.ico")

    assert (bundle.status_code, bundle.text) == (200, BUNDLE)
    assert bundle.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert (icon.status_code, icon.headers["cache-control"]) == (200, "no-cache")


def test_the_app_stays_on_its_origin_unframed_and_sends_no_referrer(web: TestClient) -> None:
    headers = web.get("/setup").headers

    assert headers["x-frame-options"] == "DENY"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    policy = dict(part.split(" ", 1) for part in headers["content-security-policy"].split("; "))
    assert policy["script-src"] == "'self'"
    assert policy["connect-src"] == "'self'"
    assert policy["frame-ancestors"] == "'none'"


def test_crash_reports_may_leave_the_origin(migrated_database_url: str, build: Path) -> None:
    settings = make_settings(
        migrated_database_url,
        web_app_dir=build,
        app_sentry_dsn="https://key@o1.ingest.de.sentry.io/42",
    )
    with TestClient(create_app(settings), base_url=TEST_BASE_URL) as client:
        policy = client.get("/").headers["content-security-policy"]

    assert "connect-src 'self' https://o1.ingest.de.sentry.io;" in policy


@pytest.mark.parametrize(
    "path", ["/api/v1/nothing", "/api/nothing", "/api", "/oauth/nothing", "/healthz/extra"]
)
def test_the_server_s_own_paths_never_fall_back_to_the_app(web: TestClient, path: str) -> None:
    response = web.get(path)

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"


def test_a_route_with_another_method_still_answers_405(web: TestClient) -> None:
    response = web.put("/api/server-info")

    assert response.status_code == 405
    assert response.headers["content-type"] == "application/problem+json"


def test_only_get_and_head_reach_the_app(web: TestClient) -> None:
    assert web.head("/tasks").status_code == 200
    assert web.post("/tasks").status_code == 404


@pytest.mark.parametrize(
    "path", ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"]
)
def test_files_outside_the_build_stay_out_of_reach(web: TestClient, build: Path, path: str) -> None:
    (build.parent / "secret.txt").write_text("secret")

    response = web.get(path)

    assert "secret" not in response.text


def test_without_a_web_app_the_server_serves_only_the_api(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"


def test_web_app_dir_must_hold_a_build(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match=r"index\.html"):
        make_settings("postgresql://unused/db", web_app_dir=tmp_path)
