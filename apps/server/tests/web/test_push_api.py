"""The push endpoints: registering a device's token, removing it, and the test push."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from factories import expo_token
from support import SignedIn, add_user, queued_jobs, sign_in_directly, with_database
from teimerr.db.database import Database
from teimerr.db.models import Client, PushDevice
from teimerr.settings import Settings

pytestmark = pytest.mark.db


def _signed_in(url: str, settings: Settings, client: Client = "ios") -> SignedIn:
    async def sign_in(database: Database) -> SignedIn:
        user_id = await add_user(database, f"user-{uuid.uuid4().hex}")
        return await sign_in_directly(database, settings, user_id, client)

    return with_database(url, sign_in)


def _tokens(url: str, user: SignedIn) -> dict[uuid.UUID, str]:
    async def read(database: Database) -> dict[uuid.UUID, str]:
        async with database.user_session(user.user_id) as db:
            rows = await db.execute(select(PushDevice.session_id, PushDevice.expo_token))
            return {row.session_id: row.expo_token for row in rows}

    return with_database(url, read)


def test_a_phone_registers_its_token_for_its_session(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings)
    token = expo_token()

    response = client.put("/api/v1/me/push-token", json={"token": token}, headers=user.headers)

    assert response.status_code == 204
    assert _tokens(migrated_database_url, user) == {user.session_id: token}


@pytest.mark.parametrize(
    "token",
    [
        "not-a-token",
        "ExponentPushToken[]",
        "ExponentPushToken[abc] trailing",
        "ExponentPushToken[ab]c]",
        f"ExponentPushToken[{'a' * 201}]",
    ],
)
def test_a_malformed_token_is_refused(
    client: TestClient, migrated_database_url: str, settings: Settings, token: str
) -> None:
    user = _signed_in(migrated_database_url, settings)

    response = client.put("/api/v1/me/push-token", json={"token": token}, headers=user.headers)

    assert response.status_code == 422
    assert _tokens(migrated_database_url, user) == {}


def test_both_token_formats_are_accepted(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings)

    for token in ("ExpoPushToken[a-B_9]", expo_token()):
        response = client.put("/api/v1/me/push-token", json={"token": token}, headers=user.headers)
        assert response.status_code == 204, response.text


def test_the_web_app_cannot_register_a_token(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings, client="web")

    response = client.put(
        "/api/v1/me/push-token", json={"token": expo_token()}, headers=user.headers
    )

    assert response.status_code == 409
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"] == "Notifications need the iOS or Android app."


def test_registering_needs_a_signed_in_device(client: TestClient) -> None:
    response = client.put("/api/v1/me/push-token", json={"token": expo_token()})

    assert response.status_code == 401


def test_a_phone_can_turn_notifications_off(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings)
    client.put("/api/v1/me/push-token", json={"token": expo_token()}, headers=user.headers)

    first = client.delete("/api/v1/me/push-token", headers=user.headers)
    again = client.delete("/api/v1/me/push-token", headers=user.headers)

    assert (first.status_code, again.status_code) == (204, 204)
    assert _tokens(migrated_database_url, user) == {}


def test_signing_out_through_the_api_removes_the_token(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    phone = _signed_in(migrated_database_url, settings)
    client.put("/api/v1/me/push-token", json={"token": expo_token()}, headers=phone.headers)
    web = with_database(
        migrated_database_url,
        lambda database: sign_in_directly(database, settings, phone.user_id, "web"),
    )

    response = client.delete(f"/api/v1/me/sessions/{phone.session_id}", headers=web.headers)

    assert response.status_code == 204
    assert _tokens(migrated_database_url, phone) == {}


def test_the_web_app_sends_a_test_push_to_the_accounts_phones(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    phone = _signed_in(migrated_database_url, settings)
    client.put("/api/v1/me/push-token", json={"token": expo_token()}, headers=phone.headers)
    web = with_database(
        migrated_database_url,
        lambda database: sign_in_directly(database, settings, phone.user_id, "web"),
    )

    response = client.post("/api/v1/me/test-push", headers=web.headers)

    assert response.status_code == 202
    assert response.json() == {"devices": 1}
    queued = [
        job
        for job in queued_jobs(migrated_database_url, "send_test_push")
        if job.args["user_id"] == str(phone.user_id)
    ]
    assert len(queued) == 1


def test_a_test_push_needs_a_device_with_notifications_on(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings)

    response = client.post("/api/v1/me/test-push", headers=user.headers)

    assert response.status_code == 409
    assert response.json()["detail"] == "No device of this account has notifications on."
