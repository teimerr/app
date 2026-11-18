import io
import json
import logging
import os
import uuid
from collections.abc import AsyncGenerator, Generator
from typing import Any

import psycopg
import pytest
import structlog
from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import make_url

from factories import new_user
from teimerr.api.deps import DatabaseDep
from teimerr.app import create_app
from teimerr.db import Database, create_db_engine
from teimerr.errors import ApiError
from teimerr.logs import configure_logging
from teimerr.migrate import upgrade
from teimerr.settings import Settings

DEFAULT_TEST_DATABASE_URL = "postgresql://teimerr:teimerr@localhost:5432/teimerr"
# Nothing listens on port 1, so connecting fails at once.
UNREACHABLE_DATABASE_URL = "postgresql://teimerr:teimerr@127.0.0.1:1/teimerr"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)
    try:
        psycopg.connect(url, connect_timeout=5).close()
    except psycopg.OperationalError as error:
        pytest.fail(
            f"Postgres is not reachable at {url}: {error}\n"
            "Start it with `docker compose up -d --wait db`, or set TEST_DATABASE_URL.",
            pytrace=False,
        )
    return url


def create_database(server_url: str) -> str:
    """An empty database on the test server, named so leftovers are easy to spot."""
    name = f"teimerr_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    return make_url(server_url).set(database=name).render_as_string(hide_password=False)


def drop_database(server_url: str, url: str) -> None:
    name = make_url(url).database
    with psycopg.connect(server_url, autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(str(name)))
        )


@pytest.fixture(scope="session")
def migrated_database_url(database_url: str) -> Generator[str]:
    """A database of its own for this test run, at the latest migration."""
    url = create_database(database_url)
    try:
        upgrade(make_settings(url).sqlalchemy_url)
        yield url
    finally:
        drop_database(database_url, url)


@pytest.fixture
async def database(migrated_database_url: str) -> AsyncGenerator[Database]:
    db = Database(create_db_engine(make_settings(migrated_database_url)))
    try:
        yield db
    finally:
        await db.dispose()


@pytest.fixture
async def alice(database: Database) -> uuid.UUID:
    return await new_user(database)


@pytest.fixture
async def bob(database: Database) -> uuid.UUID:
    return await new_user(database)


@pytest.fixture(autouse=True)
def _no_settings_from_the_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    """A developer's exported SENTRY_DSN, LOG_LEVEL or PGOPTIONS must not change results."""
    for name in [*Settings.model_fields, "pgoptions"]:
        monkeypatch.delenv(name.upper(), raising=False)


def make_settings(database_url: str, **overrides: Any) -> Settings:
    return Settings(database_url=database_url, **overrides)


@pytest.fixture
def settings(migrated_database_url: str) -> Settings:
    return make_settings(migrated_database_url)


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Generator[TestClient]:
    # As a context manager, so the lifespan runs and disposes the engine.
    with TestClient(app) as client:
        yield client


class LogCapture:
    def __init__(self) -> None:
        self.stream = io.StringIO()

    def records(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.stream.getvalue().splitlines()]

    def events(self, event: str) -> list[dict[str, Any]]:
        return [record for record in self.records() if record["event"] == event]


_LOGGERS_CONFIGURED = (
    "",
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
    "httpx2",
    "httpcore",
    "urllib3",
)


@pytest.fixture
def logs() -> Generator[LogCapture]:
    """JSON log lines, configured the way `teimerr web` does it, then put back."""
    saved_structlog = structlog.get_config()
    saved_loggers = [
        (logger, logger.handlers[:], logger.level, logger.propagate)
        for logger in map(logging.getLogger, _LOGGERS_CONFIGURED)
    ]
    capture = LogCapture()
    configure_logging("INFO", "json", stream=capture.stream)
    yield capture
    structlog.configure(**saved_structlog)
    for logger, handlers, level, propagate in saved_loggers:
        logger.handlers = handlers
        logger.setLevel(level)
        logger.propagate = propagate


# Routes that exist only in tests, to drive each kind of error through the app.
class Thing(BaseModel):
    title: str
    minutes: int


error_routes = APIRouter(prefix="/api/v1/test")


@error_routes.post("/things")
async def create_thing(thing: Thing) -> Thing:
    return thing


@error_routes.get("/conflict")
async def conflict() -> None:
    raise ApiError(409, "That task is already done.")


@error_routes.get("/unavailable")
async def unavailable() -> None:
    raise ApiError(503, "Try again later.")


@error_routes.get("/invalid-response", response_model=Thing)
async def invalid_response() -> dict[str, str]:
    # A server bug: the response breaks its own model, and FastAPI's error quotes it.
    return {"title": "Call the dentist"}


@error_routes.get("/page", response_class=HTMLResponse)
async def page() -> str:
    return "<p>Not JSON</p>"


@error_routes.get("/crash")
async def crash() -> None:
    raise RuntimeError("boom")


class Person(BaseModel):
    email: str


@error_routes.post("/database-crash")
async def database_crash(person: Person, database: DatabaseDep) -> None:
    """A real unique violation, whose message quotes the submitted email."""
    async with database.engine.connect() as connection:
        await connection.execute(text("CREATE TEMP TABLE people (email text PRIMARY KEY)"))
        for _ in range(2):
            await connection.execute(
                text("INSERT INTO people VALUES (:email)"), {"email": person.email}
            )


@pytest.fixture
def test_routes_client(app: FastAPI) -> Generator[TestClient]:
    app.include_router(error_routes)
    with TestClient(app) as client:
        yield client
