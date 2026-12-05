"""The account endpoints, the admin endpoints, and what a bearer token must be."""

import uuid

import pytest
from fastapi.testclient import TestClient

from support import (
    TEST_BASE_URL,
    SignedIn,
    add_user,
    make_settings,
    sign_in_directly,
    with_database,
)
from teimerr.db.database import Database
from teimerr.db.models import Client, UserRole
from teimerr.services import rate_limits
from teimerr.services.keys import InstanceKeys
from teimerr.services.tokens import issue_access_token
from teimerr.settings import Settings

pytestmark = pytest.mark.db


def _signed_in(
    url: str, settings: Settings, role: UserRole = "member", client: Client = "ios"
) -> SignedIn:
    async def sign_in(database: Database) -> SignedIn:
        user_id = await add_user(database, f"user-{uuid.uuid4().hex}", role=role)
        return await sign_in_directly(database, settings, user_id, client)

    return with_database(url, sign_in)


def _another_device(url: str, settings: Settings, user: SignedIn) -> SignedIn:
    return with_database(
        url, lambda database: sign_in_directly(database, settings, user.user_id, "android")
    )


def test_me_describes_the_account(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings)

    response = client.get("/api/v1/me", headers=user.headers)

    assert response.status_code == 200
    assert response.json()["id"] == str(user.user_id)
    assert response.json()["role"] == "member"


@pytest.mark.parametrize(
    ("headers", "detail"),
    [
        ({}, "Sign in first."),
        ({"Authorization": "Bearer not-a-token"}, "The access token is invalid or has expired."),
        ({"Authorization": "Basic dXNlcjpwYXNz"}, "Sign in first."),
    ],
)
def test_requests_without_a_valid_token_are_refused(
    client: TestClient, headers: dict[str, str], detail: str
) -> None:
    response = client.get("/api/v1/me", headers=headers)

    assert response.status_code == 401
    assert response.json()["detail"] == detail
    assert response.headers["www-authenticate"].startswith("Bearer")


def test_tokens_from_another_server_are_refused(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings)
    another_secret = "another-instance-secret-key-12345678"  # noqa: S105 - test value
    other = make_settings(migrated_database_url, secret_key=another_secret)
    forged = issue_access_token(
        InstanceKeys.from_settings(other),
        TEST_BASE_URL,
        user_id=user.user_id,
        session_id=user.session_id,
        client_id="teimerr-ios",
    )

    response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {forged}"})

    assert response.status_code == 401


def test_sessions_list_the_devices_and_mark_this_one(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    phone = _signed_in(migrated_database_url, settings)
    tablet = _another_device(migrated_database_url, settings, phone)

    sessions = client.get("/api/v1/me/sessions", headers=phone.headers).json()

    assert [(s["id"], s["client"], s["current"]) for s in sessions] == [
        (str(tablet.session_id), "android", False),
        (str(phone.session_id), "ios", True),
    ]


def test_revoking_a_device_signs_it_out_at_once(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    phone = _signed_in(migrated_database_url, settings)
    tablet = _another_device(migrated_database_url, settings, phone)

    revoked = client.delete(f"/api/v1/me/sessions/{tablet.session_id}", headers=phone.headers)

    assert revoked.status_code == 204
    assert client.get("/api/v1/me", headers=tablet.headers).status_code == 401
    assert client.get("/api/v1/me", headers=phone.headers).status_code == 200
    again = client.delete(f"/api/v1/me/sessions/{tablet.session_id}", headers=phone.headers)
    assert again.status_code == 404


def test_nobody_revokes_another_users_session(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    alice = _signed_in(migrated_database_url, settings)
    bob = _signed_in(migrated_database_url, settings)

    response = client.delete(f"/api/v1/me/sessions/{bob.session_id}", headers=alice.headers)

    assert response.status_code == 404
    assert client.get("/api/v1/me", headers=bob.headers).status_code == 200


def test_members_cannot_use_the_admin_endpoints(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    member = _signed_in(migrated_database_url, settings)

    for method, path in [
        ("POST", "/api/v1/admin/invites"),
        ("GET", "/api/v1/admin/invites"),
    ]:
        response = client.request(method, path, headers=member.headers, json={})
        assert response.status_code == 403, path


def test_admins_create_list_and_revoke_invites(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    admin = _signed_in(migrated_database_url, settings, role="admin")
    email = f"{admin.user_id}@example.com"

    created = client.post("/api/v1/admin/invites", headers=admin.headers, json={"email": email})
    invite = created.json()
    duplicate = client.post(
        "/api/v1/admin/invites", headers=admin.headers, json={"email": email.upper()}
    )
    listed = client.get("/api/v1/admin/invites", headers=admin.headers).json()
    revoked = client.delete(f"/api/v1/admin/invites/{invite['id']}", headers=admin.headers)
    listed_after = client.get("/api/v1/admin/invites", headers=admin.headers).json()
    replaced = client.post("/api/v1/admin/invites", headers=admin.headers, json={"email": email})

    assert created.status_code == 201
    assert invite["url"].startswith(f"{TEST_BASE_URL}/invite?code=")
    assert invite["email"] == email
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "This email already has a pending or accepted invite."
    assert [item["id"] for item in listed if item["email"] == email] == [invite["id"]]
    assert all("url" not in item for item in listed)
    assert revoked.status_code == 204
    assert invite["id"] not in [item["id"] for item in listed_after]
    assert replaced.status_code == 201


def test_an_admin_cannot_invite_their_own_email(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    admin = _signed_in(migrated_database_url, settings, role="admin")
    own_email = client.get("/api/v1/me", headers=admin.headers).json()["email"]

    response = client.post(
        "/api/v1/admin/invites", headers=admin.headers, json={"email": own_email.upper()}
    )

    assert response.status_code == 409
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"] == "You can't invite your own email address."


def test_an_invite_email_must_look_like_one(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    admin = _signed_in(migrated_database_url, settings, role="admin")

    response = client.post("/api/v1/admin/invites", headers=admin.headers, json={"email": "ada"})

    assert response.status_code == 422


def test_the_browser_gets_429_as_a_page(client: TestClient) -> None:
    callback = "/oauth/callback/google"
    statuses = {client.get(callback).status_code for _ in range(rate_limits.LOGIN.hits)}

    limited = client.get(callback)

    assert statuses == {400}
    assert limited.status_code == 429
    assert limited.headers["content-type"].startswith("text/html")
    assert 1 <= int(limited.headers["retry-after"]) <= 60
    assert "Slow down" in limited.text


def test_oauth_endpoints_answer_429_with_an_oauth_error(client: TestClient) -> None:
    form = {"grant_type": "refresh_token", "refresh_token": "x", "client_id": "teimerr-ios"}
    for _ in range(rate_limits.TOKEN.hits):
        assert client.post("/oauth/token", data=form).status_code == 400

    limited = client.post("/oauth/token", data=form)

    assert limited.status_code == 429
    assert limited.json()["error"] == "temporarily_unavailable"
    assert int(limited.headers["retry-after"]) >= 1
