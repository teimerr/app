"""Fixtures for every test folder. Helpers that tests import live in support.py."""

import logging
import os
import uuid
from collections.abc import AsyncGenerator, Generator

import psycopg
import pytest
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient

from factories import new_user
from support import (
    DEFAULT_TEST_DATABASE_URL,
    LogCapture,
    create_database,
    drop_database,
    error_routes,
    make_settings,
)
from teimerr.db.database import Database, create_db_engine
from teimerr.db.migrate import upgrade
from teimerr.observability.logs import configure_logging
from teimerr.settings import Settings
from teimerr.web.app import create_app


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


@pytest.fixture
def test_routes_client(app: FastAPI) -> Generator[TestClient]:
    """A client for an app that also serves `support.error_routes`."""
    app.include_router(error_routes)
    with TestClient(app) as client:
        yield client
