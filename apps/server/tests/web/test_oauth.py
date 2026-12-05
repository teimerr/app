"""Signing in from the apps: /oauth/authorize, the provider, /oauth/token and /oauth/revoke."""

import html
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from support import (
    NATIVE_CLIENT,
    TEST_BASE_URL,
    WEB_CLIENT,
    FakeGoogle,
    add_user,
    authorize_params,
    browser_sign_in,
    make_settings,
    pkce_pair,
    random_client_address,
    redirect_params,
    refresh,
    swap_code,
    with_database,
)
from teimerr.db.database import Database
from teimerr.db.models import AuthIdentity, DeviceSession, Invite, RefreshToken, User
from teimerr.services import invites
from teimerr.services.tokens import hash_secret
from teimerr.web.app import create_app

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("google_login")]


def _user(url: str, sub: str) -> uuid.UUID:
    return with_database(url, lambda database: add_user(database, sub))


def _new_sub() -> str:
    return f"google-{uuid.uuid4().hex}"


def _signed_in(browser: TestClient, google: FakeGoogle, url: str) -> dict[str, object]:
    sub = _new_sub()
    _user(url, sub)
    location, verifier = browser_sign_in(browser, google, sub=sub)
    response = swap_code(browser, location, verifier)
    assert response.status_code == 200, response.text
    tokens: dict[str, object] = response.json()
    return tokens


def _bearer(tokens: dict[str, object]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_an_app_signs_in_and_calls_the_api(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    sub = _new_sub()
    user_id = _user(migrated_database_url, sub)

    location, verifier = browser_sign_in(browser, google, sub=sub)
    params = redirect_params(location)
    response = swap_code(browser, location, verifier)

    assert location.startswith("teimerr://auth?")
    assert params["state"] == "app-state"
    assert params["iss"] == TEST_BASE_URL  # RFC 9207
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "Bearer"  # noqa: S105 - not a secret
    assert body["expires_in"] == 900
    assert body["refresh_token"]
    assert response.headers["cache-control"] == "no-store"
    me = browser.get("/api/v1/me", headers=_bearer(body))
    assert me.status_code == 200
    assert me.json()["id"] == str(user_id)
    sessions = browser.get("/api/v1/me/sessions", headers=_bearer(body)).json()
    assert [(s["client"], s["device_name"], s["current"]) for s in sessions] == [
        ("ios", "Ada's phone", True)
    ]


def test_google_s_metadata_and_keys_are_fetched_once(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    for _ in range(2):
        _signed_in(browser, google, migrated_database_url)

    assert google.requests.count("/.well-known/openid-configuration") == 1
    assert google.requests.count("/oauth2/v3/certs") == 1
    assert google.requests.count("/token") == 2


def test_a_code_works_once(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    sub = _new_sub()
    _user(migrated_database_url, sub)
    location, verifier = browser_sign_in(browser, google, sub=sub)

    first = swap_code(browser, location, verifier)
    second = swap_code(browser, location, verifier)

    assert first.status_code == 200
    assert (second.status_code, second.json()["error"]) == (400, "invalid_grant")


def test_a_code_needs_its_pkce_verifier(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    sub = _new_sub()
    _user(migrated_database_url, sub)
    location, _ = browser_sign_in(browser, google, sub=sub)
    other_verifier, _ = pkce_pair()

    response = swap_code(browser, location, other_verifier)

    assert (response.status_code, response.json()["error"]) == (400, "invalid_grant")


def test_a_code_belongs_to_its_client(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    sub = _new_sub()
    _user(migrated_database_url, sub)
    location, verifier = browser_sign_in(browser, google, sub=sub)

    response = swap_code(browser, location, verifier, app=("teimerr-android", "teimerr://auth"))

    assert (response.status_code, response.json()["error"]) == (400, "invalid_grant")


def test_authorization_without_pkce_goes_back_to_the_app_as_an_error(browser: TestClient) -> None:
    params = authorize_params("unused")
    del params["code_challenge"], params["code_challenge_method"]

    response = browser.get("/oauth/authorize", params=params)

    assert response.status_code == 302
    error = redirect_params(response.headers["location"])
    assert error["error"] == "invalid_request"
    assert "S256" in error["error_description"]
    assert (error["state"], error["iss"]) == ("app-state", TEST_BASE_URL)


def test_plain_pkce_is_refused(browser: TestClient) -> None:
    _, challenge = pkce_pair()
    params = authorize_params(challenge, code_challenge_method="plain")

    response = browser.get("/oauth/authorize", params=params)

    assert redirect_params(response.headers["location"])["error"] == "invalid_request"


@pytest.mark.parametrize(
    "change",
    [
        {"redirect_uri": "https://evil.example/callback"},
        {"redirect_uri": "teimerr://auth/../steal"},
        {"client_id": "someone-else"},
        {"redirect_uri": ""},
    ],
)
def test_requests_from_unknown_clients_never_redirect(
    browser: TestClient, change: dict[str, str]
) -> None:
    _, challenge = pkce_pair()
    params = {**authorize_params(challenge), **change}

    response = browser.get("/oauth/authorize", params=params)

    assert response.status_code == 400
    assert "location" not in response.headers
    assert "This sign-in link doesn't work" in html.unescape(response.text)


def test_a_new_person_needs_an_invite(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    sub = _new_sub()

    location, _ = browser_sign_in(browser, google, sub=sub)

    error = redirect_params(location)
    assert error["error"] == "access_denied"
    assert error["error_description"].startswith("This server is invite-only")
    assert error["iss"] == TEST_BASE_URL

    async def identities(database: Database) -> int:
        async with database.system_session() as db:
            count = await db.scalar(
                select(func.count()).select_from(AuthIdentity).where(AuthIdentity.subject == sub)
            )
        return count or 0

    assert with_database(migrated_database_url, identities) == 0


def _invite(url: str, email: str | None = None) -> str:
    async def create(database: Database) -> str:
        admin = await add_user(database, _new_sub(), role="admin")
        async with database.user_session(admin) as db:
            _, code = await invites.create_invite(db, created_by=admin, email=email)
        return code

    return with_database(url, create)


def test_an_invite_signs_up_one_person(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    code = _invite(migrated_database_url)

    first, verifier = browser_sign_in(browser, google, sub=_new_sub(), invite=code)
    second, _ = browser_sign_in(browser, google, sub=_new_sub(), invite=code)

    tokens = swap_code(browser, first, verifier).json()
    me = browser.get("/api/v1/me", headers=_bearer(tokens)).json()
    assert me["role"] == "member"
    assert redirect_params(second)["error_description"].startswith("This invite link has been used")

    async def used_by(database: Database) -> uuid.UUID | None:
        async with database.system_session() as db:
            return await db.scalar(
                select(Invite.used_by).where(Invite.code_hash == hash_secret(code))
            )

    assert str(with_database(migrated_database_url, used_by)) == me["id"]


@pytest.mark.parametrize(
    ("same_email", "verified", "accepted"),
    [
        (True, True, True),
        (True, False, False),
        (False, True, False),
    ],
)
def test_an_invite_for_an_email_needs_that_verified_email(
    browser: TestClient,
    google: FakeGoogle,
    migrated_database_url: str,
    same_email: bool,
    verified: bool,
    accepted: bool,
) -> None:
    recipient = f"{_new_sub()}@example.com"
    code = _invite(migrated_database_url, email=recipient)
    login_email = recipient.upper() if same_email else "eve@example.com"

    location, _ = browser_sign_in(
        browser, google, sub=_new_sub(), invite=code, email=login_email, email_verified=verified
    )

    assert ("code" in redirect_params(location)) is accepted


def test_open_sign_up_lets_anyone_in(google: FakeGoogle, migrated_database_url: str) -> None:
    settings = make_settings(migrated_database_url, signup_mode="open")
    app = create_app(settings, provider_transport=google.transport())
    with TestClient(
        app, base_url=TEST_BASE_URL, client=random_client_address(), follow_redirects=False
    ) as browser:
        location, verifier = browser_sign_in(browser, google, sub=_new_sub())
        tokens = swap_code(browser, location, verifier).json()
        me = browser.get("/api/v1/me", headers=_bearer(tokens)).json()

    assert me["role"] == "member"
    assert me["display_name"] == "Ada"


def test_cancelling_at_google_tells_the_app(browser: TestClient, google: FakeGoogle) -> None:
    _, challenge = pkce_pair()
    to_google = browser.get("/oauth/authorize", params=authorize_params(challenge))

    back = browser.get(google.deny(to_google.headers["location"]))

    assert back.status_code == 302
    assert redirect_params(back.headers["location"])["error"] == "access_denied"


def test_a_callback_without_a_sign_in_in_progress_starts_again(browser: TestClient) -> None:
    response = browser.get("/oauth/callback/google", params={"code": "x", "state": "y"})

    assert response.status_code == 400
    assert "Start again" in response.text
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


@pytest.mark.parametrize("app_client", [NATIVE_CLIENT, ("teimerr-android", "teimerr://auth")])
def test_an_expired_phone_sign_in_returns_to_the_app(
    browser: TestClient, google: FakeGoogle, app_client: tuple[str, str]
) -> None:
    _, challenge = pkce_pair()
    to_google = browser.get(
        "/oauth/authorize", params=authorize_params(challenge, client=app_client)
    )
    callback = google.consent(to_google.headers["location"], sub=_new_sub())
    browser.cookies.clear()

    response = browser.get(callback)

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith("teimerr://auth?")
    assert redirect_params(location) == {
        "error": "invalid_request",
        "error_description": "This sign-in has expired or was started elsewhere. Start again.",
    }
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"


def test_a_callback_for_another_provider_returns_an_error_to_the_app(
    browser: TestClient, google: FakeGoogle
) -> None:
    _, challenge = pkce_pair()
    to_google = browser.get("/oauth/authorize", params=authorize_params(challenge))
    callback = google.consent(to_google.headers["location"], sub=_new_sub())

    response = browser.get(callback.replace("/oauth/callback/google", "/oauth/callback/oidc"))

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith("teimerr://auth?")
    assert redirect_params(location)["error"] == "invalid_request"


@pytest.mark.parametrize("login_method", ["", "oidc", "apple", "nonsense"])
def test_an_unknown_login_method_goes_back_to_the_app(
    browser: TestClient, login_method: str
) -> None:
    _, challenge = pkce_pair()

    response = browser.get(
        "/oauth/authorize", params=authorize_params(challenge, login_method=login_method)
    )

    assert response.status_code == 302
    error = redirect_params(response.headers["location"])
    assert error["error"] == "invalid_request"
    assert "login_method" in error["error_description"]
    assert (error["state"], error["iss"]) == ("app-state", TEST_BASE_URL)


def test_an_unreachable_provider_goes_back_to_the_app(
    browser: TestClient, google: FakeGoogle
) -> None:
    google.reachable = False
    _, challenge = pkce_pair()

    response = browser.get("/oauth/authorize", params=authorize_params(challenge))

    assert response.status_code == 302
    assert redirect_params(response.headers["location"])["error"] == "temporarily_unavailable"


def test_an_instance_without_providers_says_so_to_the_app(fresh_url: str) -> None:
    app = create_app(make_settings(fresh_url))
    with TestClient(
        app, base_url=TEST_BASE_URL, client=random_client_address(), follow_redirects=False
    ) as browser:
        _, challenge = pkce_pair()
        response = browser.get("/oauth/authorize", params=authorize_params(challenge))

    assert redirect_params(response.headers["location"])["error"] == "invalid_request"


def test_a_callback_with_a_forged_state_goes_nowhere(
    browser: TestClient, google: FakeGoogle
) -> None:
    _, challenge = pkce_pair()
    to_google = browser.get("/oauth/authorize", params=authorize_params(challenge))
    callback = google.consent(to_google.headers["location"], sub=_new_sub())

    forged = browser.get(callback.replace("state=", "state=forged"))

    assert redirect_params(forged.headers["location"])["error"] == "access_denied"


def test_the_flow_cookie_is_signed_secure_and_lax(browser: TestClient) -> None:
    _, challenge = pkce_pair()

    response = browser.get("/oauth/authorize", params=authorize_params(challenge))

    assert response.status_code == 302
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("teimerr_flow=")
    assert "secure" in cookie.lower()
    assert "httponly" in cookie.lower()
    assert "samesite=lax" in cookie.lower()


def test_refreshing_hands_out_a_new_refresh_token(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    tokens = _signed_in(browser, google, migrated_database_url)

    refreshed = refresh(browser, str(tokens["refresh_token"]))

    assert refreshed.status_code == 200
    body = refreshed.json()
    assert body["refresh_token"] != tokens["refresh_token"]
    assert browser.get("/api/v1/me", headers=_bearer(body)).status_code == 200
    again = refresh(browser, body["refresh_token"])
    assert again.status_code == 200


def test_a_refresh_token_sent_twice_at_once_is_refused_without_harm(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    tokens = _signed_in(browser, google, migrated_database_url)
    first = refresh(browser, str(tokens["refresh_token"]))

    raced = refresh(browser, str(tokens["refresh_token"]))

    assert (raced.status_code, raced.json()["error"]) == (400, "invalid_grant")
    assert refresh(browser, first.json()["refresh_token"]).status_code == 200


def test_a_reused_refresh_token_signs_the_session_out(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    tokens = _signed_in(browser, google, migrated_database_url)
    stolen = str(tokens["refresh_token"])
    current = refresh(browser, stolen).json()

    async def used_a_minute_ago(database: Database) -> None:
        async with database.system_session() as db:
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.token_hash == hash_secret(stolen))
                .values(used_at=func.now() - timedelta(minutes=1))
            )

    with_database(migrated_database_url, used_a_minute_ago)

    reused = refresh(browser, stolen)

    assert (reused.status_code, reused.json()["error"]) == (400, "invalid_grant")
    assert refresh(browser, current["refresh_token"]).status_code == 400
    assert browser.get("/api/v1/me", headers=_bearer(current)).status_code == 401


def test_a_refresh_token_belongs_to_its_client(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    tokens = _signed_in(browser, google, migrated_database_url)

    response = refresh(browser, str(tokens["refresh_token"]), client_id="teimerr-android")

    assert (response.status_code, response.json()["error"]) == (400, "invalid_grant")


@pytest.mark.parametrize("token_kind", ["refresh_token", "access_token"])
def test_revoking_either_token_signs_the_session_out(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str, token_kind: str
) -> None:
    tokens = _signed_in(browser, google, migrated_database_url)

    revoked = browser.post(
        "/oauth/revoke", data={"token": tokens[token_kind], "client_id": "teimerr-ios"}
    )

    assert revoked.status_code == 200
    assert browser.get("/api/v1/me", headers=_bearer(tokens)).status_code == 401
    assert refresh(browser, str(tokens["refresh_token"])).status_code == 400


def test_revoking_an_unknown_token_succeeds_quietly(browser: TestClient) -> None:
    response = browser.post("/oauth/revoke", data={"token": "nonsense", "client_id": "teimerr-ios"})

    assert response.status_code == 200


def test_the_web_app_never_sees_its_refresh_token(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    sub = _new_sub()
    _user(migrated_database_url, sub)
    location, verifier = browser_sign_in(browser, google, sub=sub, client=WEB_CLIENT)

    response = swap_code(browser, location, verifier, app=WEB_CLIENT)

    assert location.startswith(f"{TEST_BASE_URL}/auth?")
    assert response.status_code == 200
    assert "refresh_token" not in response.json()
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("teimerr_refresh=")
    for attribute in ("httponly", "secure", "samesite=strict", "path=/oauth/token"):
        assert attribute in cookie.lower()

    refreshed = refresh(browser, None, client_id="teimerr-web")

    assert refreshed.status_code == 200
    assert "refresh_token" not in refreshed.json()
    assert refreshed.cookies["teimerr_refresh"] != response.cookies["teimerr_refresh"]

    signed_out = browser.post(
        "/oauth/revoke",
        data={"token": refreshed.json()["access_token"], "client_id": "teimerr-web"},
    )
    assert 'teimerr_refresh=""' in signed_out.headers["set-cookie"]
    assert refresh(browser, None, client_id="teimerr-web").status_code == 400


def test_a_tab_that_loses_a_refresh_race_keeps_the_new_cookie(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    sub = _new_sub()
    _user(migrated_database_url, sub)
    location, verifier = browser_sign_in(browser, google, sub=sub, client=WEB_CLIENT)
    swapped = swap_code(browser, location, verifier, app=WEB_CLIENT)
    old_cookie = swapped.cookies["teimerr_refresh"]
    refresh(browser, None, client_id="teimerr-web")

    # The other tab still sends the cookie it had when it started.
    raced = browser.post(
        "/oauth/token",
        data={"grant_type": "refresh_token", "client_id": "teimerr-web"},
        headers={"Cookie": f"teimerr_refresh={old_cookie}"},
    )

    assert raced.status_code == 400
    assert "set-cookie" not in raced.headers
    assert refresh(browser, None, client_id="teimerr-web").status_code == 200


def test_deleting_the_account_ends_every_session(
    browser: TestClient, google: FakeGoogle, migrated_database_url: str
) -> None:
    tokens = _signed_in(browser, google, migrated_database_url)
    user_id = browser.get("/api/v1/me", headers=_bearer(tokens)).json()["id"]

    deleted = browser.delete("/api/v1/me", headers=_bearer(tokens))

    assert deleted.status_code == 204
    assert browser.get("/api/v1/me", headers=_bearer(tokens)).status_code == 401
    assert refresh(browser, str(tokens["refresh_token"])).status_code == 400

    async def leftovers(database: Database) -> list[int]:
        async with database.system_session() as db:
            return [
                await db.scalar(select(func.count()).select_from(table).where(column == user_id))
                or 0
                for table, column in (
                    (User, User.id),
                    (DeviceSession, DeviceSession.user_id),
                    (RefreshToken, RefreshToken.user_id),
                )
            ]

    assert with_database(migrated_database_url, leftovers) == [0, 0, 0]


def test_native_clients_use_the_app_scheme() -> None:
    assert NATIVE_CLIENT == ("teimerr-ios", "teimerr://auth")
