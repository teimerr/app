"""The setup screen's API and its test sign-in (decisions 0005, 0015 and 0022).

The web app enters a setup code, then the provider to test, then signs in
through that provider with `setup_code` on /oauth/authorize. These tests play
the web app and the browser, on a new instance each unless they say otherwise.
"""

import uuid
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from support import (
    NATIVE_CLIENT,
    TEST_BASE_URL,
    WEB_CLIENT,
    FakeGoogle,
    add_user,
    authorize_params,
    make_settings,
    pkce_pair,
    random_client_address,
    redirect_params,
    sign_in_directly,
    swap_code,
    with_database,
)
from teimerr.db.database import Database
from teimerr.db.models import LoginProvider, SetupCode, SetupPurpose, User, UserRole
from teimerr.services import setup
from teimerr.services.keys import InstanceKeys
from teimerr.web.app import create_app
from teimerr.web.routes.oauth import (
    SETUP_CODE_GONE,
    SETUP_ONLY_ON_WEB,
    SETUP_SAVED_FOR_SOMEONE_ELSE,
    SETUP_TEST_FAILED,
)

pytestmark = pytest.mark.db


@pytest.fixture
def new_instance(fresh_url: str, google: FakeGoogle) -> Generator[TestClient]:
    """A browser on a new instance: no users, no login provider."""
    app = create_app(make_settings(fresh_url), provider_transport=google.transport())
    with TestClient(
        app, base_url=TEST_BASE_URL, client=random_client_address(), follow_redirects=False
    ) as browser:
        yield browser


def _code(url: str, purpose: SetupPurpose, created_by: uuid.UUID | None = None) -> str:
    async def issue(database: Database) -> str:
        async with database.system_session() as db:
            return (await setup.issue(db, purpose, created_by=created_by)).code

    return with_database(url, issue)


def _provider(google: FakeGoogle, code: str, **changes: str) -> dict[str, str]:
    return {
        "code": code,
        "kind": "google",
        "client_id": google.client_id,
        "client_secret": google.client_secret,
        **changes,
    }


def _test_sign_in(
    browser: TestClient,
    google: FakeGoogle,
    code: str,
    *,
    sub: str,
    client: tuple[str, str] = WEB_CLIENT,
) -> tuple[str, str]:
    """The setup screen's test sign-in. The redirect back to the app, and the PKCE verifier."""
    verifier, challenge = pkce_pair()
    params = authorize_params(challenge, client, setup_code=code)
    to_google = browser.get("/oauth/authorize", params=params)
    assert to_google.status_code == 302, to_google.text
    location = to_google.headers["location"]
    if not location.startswith("https://accounts.google.com/"):
        return location, verifier
    back = browser.get(google.consent(location, sub=sub))
    assert back.status_code == 302, back.text
    return back.headers["location"], verifier


def _providers(url: str) -> list[tuple[str, str]]:
    async def read(database: Database) -> list[tuple[str, str]]:
        async with database.system_session() as db:
            rows = await db.execute(select(LoginProvider.kind, LoginProvider.client_id))
            return [(kind, client_id) for kind, client_id in rows]

    return with_database(url, read)


def _users(url: str) -> list[tuple[str, str]]:
    async def read(database: Database) -> list[tuple[str, str]]:
        async with database.system_session() as db:
            rows = await db.execute(select(User.email, User.role).order_by(User.id))
            return [(email, role) for email, role in rows]

    return with_database(url, read)


def _error(location: str) -> tuple[str, str]:
    params = redirect_params(location)
    return params["error"], params["error_description"]


def test_a_code_opens_setup_and_shows_the_redirect_uri(
    new_instance: TestClient, fresh_url: str
) -> None:
    code = _code(fresh_url, "start")

    response = new_instance.post("/api/v1/setup/code", json={"code": code.lower()})

    assert response.status_code == 200
    assert response.json() == {
        "purpose": "start",
        "providers": [{"kind": "google", "redirect_uri": f"{TEST_BASE_URL}/oauth/callback/google"}],
        "configured": [],
    }


@pytest.mark.parametrize("code", ["WRONG-CODE-12345-ABCDE", "x"])
def test_a_wrong_code_is_refused_as_a_problem(new_instance: TestClient, code: str) -> None:
    entered = new_instance.post("/api/v1/setup/code", json={"code": code})
    provider = new_instance.put(
        "/api/v1/setup/provider",
        json={"code": code, "kind": "google", "client_id": "a", "client_secret": "b"},
    )

    for response in (entered, provider):
        assert response.status_code == 404
        assert response.headers["content-type"] == "application/problem+json"


def test_a_new_instance_s_first_admin_sets_up_google_and_is_signed_in(
    new_instance: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    code = _code(fresh_url, "start")

    entered = new_instance.put("/api/v1/setup/provider", json=_provider(google, code))
    assert entered.status_code == 204
    assert _providers(fresh_url) == []  # nothing is saved before the test sign-in
    location, verifier = _test_sign_in(new_instance, google, code, sub="first")
    tokens = swap_code(new_instance, location, verifier, WEB_CLIENT)
    me = new_instance.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {tokens.json()['access_token']}"}
    )

    assert location.startswith(f"{TEST_BASE_URL}/auth?")
    assert tokens.status_code == 200
    assert me.json()["role"] == "admin"
    assert _providers(fresh_url) == [("google", google.client_id)]
    assert _users(fresh_url) == [("first@example.com", "admin")]
    info = new_instance.get("/api/server-info").json()
    assert info["login_methods"] == ["google"]


def test_a_failed_test_sign_in_saves_nothing_and_the_code_still_works(
    new_instance: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    code = _code(fresh_url, "start")
    new_instance.put(
        "/api/v1/setup/provider",
        json=_provider(google, code, client_secret="typo"),  # noqa: S106 - test value
    )

    location, _ = _test_sign_in(new_instance, google, code, sub="first")

    assert _error(location) == ("access_denied", SETUP_TEST_FAILED)
    assert (_providers(fresh_url), _users(fresh_url)) == ([], [])
    new_instance.put("/api/v1/setup/provider", json=_provider(google, code))
    location, _ = _test_sign_in(new_instance, google, code, sub="first")
    assert "code" in redirect_params(location)


def test_a_test_sign_in_needs_a_provider_entered_for_its_code(
    new_instance: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    code = _code(fresh_url, "start")

    location, _ = _test_sign_in(new_instance, google, code, sub="first")

    assert _error(location) == ("access_denied", SETUP_CODE_GONE)


def test_a_test_sign_in_with_a_wrong_code_goes_back_to_the_app(
    new_instance: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    code = _code(fresh_url, "start")
    new_instance.put("/api/v1/setup/provider", json=_provider(google, code))

    location, _ = _test_sign_in(new_instance, google, "WRONG-CODE-12345-ABCDE", sub="first")

    assert _error(location) == ("access_denied", SETUP_CODE_GONE)


def test_setup_runs_only_in_the_web_app(
    new_instance: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    code = _code(fresh_url, "start")
    new_instance.put("/api/v1/setup/provider", json=_provider(google, code))

    location, _ = _test_sign_in(new_instance, google, code, sub="first", client=NATIVE_CLIENT)

    assert location.startswith("teimerr://auth?")
    assert _error(location) == ("invalid_request", SETUP_ONLY_ON_WEB)
    assert _providers(fresh_url) == []


def test_a_code_works_for_one_setup(
    new_instance: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    code = _code(fresh_url, "cli")
    new_instance.put("/api/v1/setup/provider", json=_provider(google, code))
    _test_sign_in(new_instance, google, code, sub="first")

    again = new_instance.put("/api/v1/setup/provider", json=_provider(google, code))
    location, _ = _test_sign_in(new_instance, google, code, sub="second")

    assert again.status_code == 404
    assert _error(location) == ("access_denied", SETUP_CODE_GONE)
    assert _users(fresh_url) == [("first@example.com", "admin")]


def test_the_code_keeps_no_secret_once_setup_is_done(
    new_instance: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    code = _code(fresh_url, "start")
    new_instance.put("/api/v1/setup/provider", json=_provider(google, code))
    _test_sign_in(new_instance, google, code, sub="first")

    async def read(database: Database) -> list[Any]:
        async with database.system_session() as db:
            return list(await db.scalars(select(SetupCode.test_client_secret_ct)))

    # The app's start issued a code of its own, unused.
    assert set(with_database(fresh_url, read)) == {None}


def test_the_provider_waits_encrypted(
    new_instance: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    code = _code(fresh_url, "start")
    new_instance.put("/api/v1/setup/provider", json=_provider(google, code))

    async def read(database: Database) -> SetupCode | None:
        async with database.system_session() as db:
            return await db.scalar(select(SetupCode).where(SetupCode.test_kind.is_not(None)))

    row = with_database(fresh_url, read)
    assert row is not None
    assert row.test_client_secret_ct is not None
    assert row.test_key_version is not None
    assert google.client_secret.encode() not in row.test_client_secret_ct
    keys = InstanceKeys.from_settings(make_settings(fresh_url))
    assert keys.decrypt(row.test_client_secret_ct, row.test_key_version) == google.client_secret


def test_an_admin_s_link_saves_the_provider_and_signs_in_only_known_people(
    new_instance: TestClient, google: FakeGoogle, fresh_url: str
) -> None:
    admin = with_database(fresh_url, lambda database: add_user(database, "admin", "admin"))
    stranger_code = _code(fresh_url, "admin", created_by=admin)
    admin_code = _code(fresh_url, "admin", created_by=admin)

    new_instance.put("/api/v1/setup/provider", json=_provider(google, stranger_code))
    stranger, _ = _test_sign_in(new_instance, google, stranger_code, sub="stranger")
    new_instance.put("/api/v1/setup/provider", json=_provider(google, admin_code))
    known, _ = _test_sign_in(new_instance, google, admin_code, sub="admin")

    assert _error(stranger) == ("access_denied", SETUP_SAVED_FOR_SOMEONE_ELSE)
    assert "code" in redirect_params(known)
    assert _providers(fresh_url) == [("google", google.client_id)]
    assert _users(fresh_url) == [("admin@example.com", "admin")]


def test_admins_get_a_setup_link_and_members_do_not(
    client: TestClient, migrated_database_url: str
) -> None:
    settings = make_settings(migrated_database_url)

    async def sign_in(database: Database, role: UserRole) -> dict[str, str]:
        user_id = await add_user(database, f"user-{uuid.uuid4().hex}", role)
        return (await sign_in_directly(database, settings, user_id)).headers

    admin = with_database(migrated_database_url, lambda db: sign_in(db, "admin"))
    member = with_database(migrated_database_url, lambda db: sign_in(db, "member"))

    link = client.post("/api/v1/admin/setup-link", headers=admin)
    refused = client.post("/api/v1/admin/setup-link", headers=member)

    assert (link.status_code, refused.status_code) == (201, 403)
    url: str = link.json()["url"]
    assert url.startswith(f"{TEST_BASE_URL}/setup?code=")
    entered = client.post("/api/v1/setup/code", json={"code": redirect_params(url)["code"]})
    assert entered.json()["purpose"] == "admin"
