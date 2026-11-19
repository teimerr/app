from fastapi.testclient import TestClient

from support import TEST_BASE_URL, LogCapture, make_settings, with_database
from teimerr.db.database import Database
from teimerr.services import setup
from teimerr.web.app import create_app


def test_a_new_instance_logs_a_setup_code(fresh_url: str, logs: LogCapture) -> None:
    with TestClient(create_app(make_settings(fresh_url))):
        (logged,) = logs.events("setup_code")

    async def check(database: Database) -> bool:
        async with database.system_session() as db:
            return await setup.check(db, logged["code"]) is not None

    assert logged["url"] == f"{TEST_BASE_URL}/setup"
    assert with_database(fresh_url, check)


def test_an_instance_with_users_logs_no_setup_code(client: TestClient, logs: LogCapture) -> None:
    client.get("/healthz")

    assert logs.events("setup_code") == []
