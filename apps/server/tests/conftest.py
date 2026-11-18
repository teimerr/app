import os

import psycopg
import pytest

DEFAULT_TEST_DATABASE_URL = "postgresql://teimerr:teimerr@localhost:5432/teimerr"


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
