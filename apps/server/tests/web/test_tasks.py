"""The task endpoints: list, add, complete and reopen, each user seeing only their own."""

import uuid

import pytest
from fastapi.testclient import TestClient

from support import SignedIn, add_user, sign_in_directly, with_database
from teimerr.db.database import Database
from teimerr.settings import Settings

pytestmark = pytest.mark.db


def _signed_in(url: str, settings: Settings) -> SignedIn:
    async def sign_in(database: Database) -> SignedIn:
        user_id = await add_user(database, f"user-{uuid.uuid4().hex}")
        return await sign_in_directly(database, settings, user_id)

    return with_database(url, sign_in)


def test_a_user_adds_completes_and_reopens_a_task(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings)

    created = client.post(
        "/api/v1/tasks", json={"title": "  Water the plants "}, headers=user.headers
    )
    task = created.json()
    done = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"status": "done"}, headers=user.headers
    )
    reopened = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"status": "open"}, headers=user.headers
    )
    listed = client.get("/api/v1/tasks", headers=user.headers)

    assert created.status_code == 201
    assert (task["title"], task["status"]) == ("Water the plants", "open")
    assert done.json()["status"] == "done"
    assert reopened.json()["status"] == "open"
    assert [(t["id"], t["status"]) for t in listed.json()] == [(task["id"], "open")]


def test_tasks_are_listed_newest_first(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings)
    for title in ["first", "second", "third"]:
        client.post("/api/v1/tasks", json={"title": title}, headers=user.headers)

    listed = client.get("/api/v1/tasks", headers=user.headers).json()

    assert [task["title"] for task in listed] == ["third", "second", "first"]


def test_an_app_retrying_with_its_id_adds_the_task_once(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    user = _signed_in(migrated_database_url, settings)
    body = {"id": str(uuid.uuid7()), "title": "Call Ada"}

    first = client.post("/api/v1/tasks", json=body, headers=user.headers)
    retry = client.post("/api/v1/tasks", json=body, headers=user.headers)

    assert (first.status_code, retry.status_code) == (201, 201)
    assert first.json() == retry.json()
    assert len(client.get("/api/v1/tasks", headers=user.headers).json()) == 1


def test_users_see_and_change_only_their_own_tasks(
    client: TestClient, migrated_database_url: str, settings: Settings
) -> None:
    alice = _signed_in(migrated_database_url, settings)
    bob = _signed_in(migrated_database_url, settings)
    task = client.post("/api/v1/tasks", json={"title": "Alice's"}, headers=alice.headers).json()

    listed = client.get("/api/v1/tasks", headers=bob.headers)
    changed = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"status": "done"}, headers=bob.headers
    )
    taken = client.post(
        "/api/v1/tasks", json={"id": task["id"], "title": "Bob's"}, headers=bob.headers
    )

    assert listed.json() == []
    assert changed.status_code == 404
    assert changed.headers["content-type"] == "application/problem+json"
    assert taken.status_code == 409
    assert client.get("/api/v1/tasks", headers=alice.headers).json()[0]["status"] == "open"


@pytest.mark.parametrize("title", ["", "   ", "x" * 501])
def test_a_task_needs_a_title_of_up_to_500_characters(
    client: TestClient, migrated_database_url: str, settings: Settings, title: str
) -> None:
    user = _signed_in(migrated_database_url, settings)

    response = client.post("/api/v1/tasks", json={"title": title}, headers=user.headers)

    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == ["body", "title"]


def test_tasks_need_a_signed_in_caller(client: TestClient) -> None:
    for method, path in [("GET", "/api/v1/tasks"), ("POST", "/api/v1/tasks")]:
        response = client.request(method, path, json={"title": "x"})
        assert response.status_code == 401, path
