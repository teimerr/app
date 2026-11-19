"""/setup: the first admin, changing the login provider, and getting back in when locked out."""

import html
import uuid
from collections.abc import Generator

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from support import (
    TEST_BASE_URL,
    FakeGoogle,
    LogCapture,
    add_user,
    authorize_params,
    make_settings,
    pkce_pair,
    random_client_address,
    with_database,
)
from teimerr.db.database import Database
from teimerr.db.models import LoginProvider, SetupPurpose, User, UserRole
from teimerr.services import setup
from teimerr.services.keys import InstanceKeys
from teimerr.web.app import create_app

pytestmark = pytest.mark.db


@pytest.fixture
def fresh_browser(fresh_url: str, google: FakeGoogle) -> Generator[TestClient]:
    app = create_app(make_settings(fresh_url), provider_transport=google.transport())
    with TestClient(
        app, base_url=TEST_BASE_URL, client=random_client_address(), follow_redirects=False
    ) as client:
        yield client


def _text(response: httpx2.Response) -> str:
    return html.unescape(response.text)


def _issue(url: str, purpose: SetupPurpose, created_by: uuid.UUID | None = None) -> str:
    async def issue(database: Database) -> str:
        async with database.system_session() as db:
            return (await setup.issue(db, purpose, created_by=created_by)).code

    return with_database(url, issue)


def _finish_setup(
    browser: TestClient, google: FakeGoogle, code: str, *, sub: str, secret: str | None = None
) -> httpx2.Response:
    entered = browser.post("/setup", data={"code": code})
    assert (entered.status_code, entered.headers["location"]) == (303, "/setup/provider")
    to_google = browser.post(
        "/setup/provider",
        data={
            "kind": "google",
            "client_id": google.client_id,
            "client_secret": secret or google.client_secret,
        },
    )
    assert to_google.status_code == 302, to_google.text
    return browser.get(google.consent(to_google.headers["location"], sub=sub))


def _users(url: str) -> list[tuple[str, UserRole]]:
    async def users(database: Database) -> list[tuple[str, UserRole]]:
        async with database.system_session() as db:
            rows = await db.execute(select(User.email, User.role).order_by(User.id))
        return [(email, role) for email, role in rows]

    return with_database(url, users)


def _provider(url: str) -> tuple[str, str] | None:
    async def provider(database: Database) -> tuple[str, str] | None:
        async with database.system_session() as db:
            row = await db.scalar(select(LoginProvider))
        if row is None:
            return None
        keys = InstanceKeys.from_settings(make_settings(url))
        return row.client_id, keys.decrypt(row.client_secret_ct, row.key_version)

    return with_database(url, provider)


def test_a_new_instance_logs_a_code_and_its_first_admin_sets_it_up(
    fresh_url: str, google: FakeGoogle, logs: LogCapture
) -> None:
    app = create_app(make_settings(fresh_url), provider_transport=google.transport())
    with TestClient(
        app, base_url=TEST_BASE_URL, client=random_client_address(), follow_redirects=False
    ) as browser:
        (logged,) = logs.events("setup_code")
        assert logged["url"] == f"{TEST_BASE_URL}/setup"
        assert browser.get("/api/server-info").json()["login_methods"] == []

        form = browser.get("/setup/provider")
        assert (form.status_code, form.headers["location"]) == (303, "/setup")
        done = _finish_setup(browser, google, logged["code"], sub="first-admin")
        info = browser.get("/api/server-info").json()

    assert done.status_code == 200
    assert "You're an admin" in _text(done)
    assert _users(fresh_url) == [("first-admin@example.com", "admin")]
    assert _provider(fresh_url) == (google.client_id, google.client_secret)
    assert info["login_methods"] == ["google"]


def test_the_provider_form_shows_the_redirect_uri_to_register(
    fresh_browser: TestClient, fresh_url: str
) -> None:
    fresh_browser.post("/setup", data={"code": _issue(fresh_url, "start")})

    form = fresh_browser.get("/setup/provider")

    assert form.status_code == 200
    assert f"{TEST_BASE_URL}/oauth/callback/google" in form.text


def test_a_failed_test_sign_in_saves_nothing(
    fresh_browser: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    code = _issue(fresh_url, "start")

    mistyped = "mistyped"
    failed = _finish_setup(fresh_browser, google, code, sub="admin", secret=mistyped)

    assert failed.status_code == 400
    assert "test sign-in didn't work" in _text(failed)
    assert _provider(fresh_url) is None
    assert _users(fresh_url) == []
    # The code still works, so the admin can correct the secret.
    retried = _finish_setup(fresh_browser, google, code, sub="admin")
    assert retried.status_code == 200


def test_an_unreachable_provider_is_reported_on_the_form(
    fresh_browser: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    fresh_browser.post("/setup", data={"code": _issue(fresh_url, "start")})
    google.reachable = False

    response = fresh_browser.post(
        "/setup/provider",
        data={"kind": "google", "client_id": google.client_id, "client_secret": "x"},
    )

    assert response.status_code == 502
    assert "can't be reached" in _text(response)


@pytest.mark.parametrize("code", ["", "WRONG-CODE", "0000-0000-0000-0000-0000"])
def test_wrong_codes_open_nothing(fresh_browser: TestClient, code: str) -> None:
    response = fresh_browser.post("/setup", data={"code": code})

    assert response.status_code == 400
    assert "That code is wrong" in response.text


def test_codes_survive_retyping(fresh_browser: TestClient, fresh_url: str) -> None:
    code = _issue(fresh_url, "start")
    retyped = code.lower().replace("-", " ").replace("0", "o").replace("1", "l")

    response = fresh_browser.post("/setup", data={"code": retyped})

    assert response.status_code == 303


def test_a_code_works_once(fresh_browser: TestClient, google: FakeGoogle, fresh_url: str) -> None:
    code = _issue(fresh_url, "start")
    _finish_setup(fresh_browser, google, code, sub="admin")

    again = fresh_browser.post("/setup", data={"code": code})

    assert again.status_code == 400


def test_a_start_code_stops_working_once_someone_has_signed_up(
    fresh_browser: TestClient, fresh_url: str
) -> None:
    code = _issue(fresh_url, "start")
    with_database(fresh_url, lambda database: add_user(database, "someone"))

    response = fresh_browser.post("/setup", data={"code": code})

    assert response.status_code == 400


def test_a_code_from_the_cli_makes_whoever_finishes_an_admin(
    fresh_browser: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    with_database(fresh_url, lambda database: add_user(database, "member"))

    done = _finish_setup(fresh_browser, google, _issue(fresh_url, "cli"), sub="member")

    assert done.status_code == 200
    assert _users(fresh_url) == [("member@example.com", "admin")]


def test_an_admin_link_changes_the_provider_but_no_accounts(
    fresh_browser: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    admin = with_database(fresh_url, lambda database: add_user(database, "admin", role="admin"))
    code = _issue(fresh_url, "admin", created_by=admin)

    opened = fresh_browser.get("/setup", params={"code": code})
    to_google = fresh_browser.post(
        "/setup/provider",
        data={"kind": "google", "client_id": google.client_id, "client_secret": "new-secret"},
    )
    google.client_secret = "new-secret"  # noqa: S105 - test value
    done = fresh_browser.get(google.consent(to_google.headers["location"], sub="stranger"))

    assert (opened.status_code, opened.headers["location"]) == (303, "/setup/provider")
    assert done.status_code == 200
    assert "You're an admin" not in _text(done)
    assert _provider(fresh_url) == (google.client_id, "new-secret")
    assert _users(fresh_url) == [("admin@example.com", "admin")]


@pytest.mark.parametrize("origin", ["https://evil.example", "null"])
def test_setup_forms_refuse_other_sites(
    fresh_browser: TestClient, fresh_url: str, origin: str
) -> None:
    response = fresh_browser.post(
        "/setup", data={"code": _issue(fresh_url, "start")}, headers={"Origin": origin}
    )

    assert response.status_code == 403


def test_setup_forms_accept_posts_from_their_own_pages(
    fresh_browser: TestClient, fresh_url: str
) -> None:
    page = fresh_browser.get("/setup")
    response = fresh_browser.post(
        "/setup", data={"code": _issue(fresh_url, "start")}, headers={"Origin": TEST_BASE_URL}
    )

    # Under no-referrer, browsers would post with `Origin: null` and be refused.
    assert page.headers["referrer-policy"] == "same-origin"
    assert response.status_code == 303


def test_the_login_page_says_when_setup_is_unfinished(fresh_browser: TestClient) -> None:
    _, challenge = pkce_pair()

    response = fresh_browser.get("/oauth/authorize", params=authorize_params(challenge))

    assert response.status_code == 200
    assert "isn't set up yet" in _text(response)
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
