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
    TEST_BASE_URL,
    FakeGoogle,
    LogCapture,
    create_database,
    drop_database,
    error_routes,
    make_settings,
    random_client_address,
    save_google,
    with_database,
)
from teimerr.db.database import Database, create_db_engine
from teimerr.db.migrate import upgrade
from teimerr.observability.logs import configure_logging
from teimerr.settings import Settings
from teimerr.web.app import create_app


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--expo",
        action="store_true",
        help="Also run the tests marked expo, which call Expo's real push API",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Leave out the tests that call Expo unless --expo asks for them.

    An option, not `-m "not expo"` in addopts: any -m on the command line,
    such as `-m db`, would replace that and call Expo unasked.
    """
    if config.getoption("--expo"):
        return
    calls_expo = [item for item in items if item.get_closest_marker("expo") is not None]
    if calls_expo:
        config.hook.pytest_deselected(items=calls_expo)
        items[:] = [item for item in items if item.get_closest_marker("expo") is None]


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
def fresh_url(database_url: str) -> Generator[str]:
    """A database of its own for one test: a new instance, without users or providers."""
    url = create_database(database_url)
    try:
        upgrade(make_settings(url).sqlalchemy_url)
        yield url
    finally:
        drop_database(database_url, url)


@pytest.fixture
async def fresh_database(fresh_url: str) -> AsyncGenerator[Database]:
    db = Database(create_db_engine(make_settings(fresh_url)))
    try:
        yield db
    finally:
        await db.dispose()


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
def no_login_providers(migrated_database_url: str) -> None:
    """Login providers are instance-wide, so a test that counts them starts without any."""
    with psycopg.connect(migrated_database_url) as conn:
        conn.execute("SET ROLE teimerr_system")
        conn.execute("DELETE FROM login_providers")


@pytest.fixture
def settings(migrated_database_url: str) -> Settings:
    return make_settings(migrated_database_url)


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle()


@pytest.fixture
def app(settings: Settings, google: FakeGoogle) -> FastAPI:
    return create_app(settings, provider_transport=google.transport())


@pytest.fixture
def google_login(migrated_database_url: str, settings: Settings, google: FakeGoogle) -> None:
    """The instance offers Google sign-in, through the fake Google."""
    with_database(migrated_database_url, lambda database: save_google(database, settings, google))


@pytest.fixture
def browser(app: FastAPI) -> Generator[TestClient]:
    """A client that, like a browser, keeps cookies, and stops at every redirect."""
    with TestClient(
        app, base_url=TEST_BASE_URL, client=random_client_address(), follow_redirects=False
    ) as client:
        yield client


@pytest.fixture
def client(app: FastAPI) -> Generator[TestClient]:
    # As a context manager, so the lifespan runs and disposes the engine.
    with TestClient(app, base_url=TEST_BASE_URL, client=random_client_address()) as client:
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
