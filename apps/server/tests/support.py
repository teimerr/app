"""Helpers that tests import. Fixtures live in conftest.py, which pytest loads itself.

pytest puts this folder on the path (`pythonpath` in pyproject.toml), so a test
in any subfolder imports these as `from support import …`.
"""

import io
import json
import uuid
from typing import Any

import psycopg
from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from psycopg import sql
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import make_url

from teimerr.settings import Settings
from teimerr.web.deps import DatabaseDep
from teimerr.web.errors import ApiError

DEFAULT_TEST_DATABASE_URL = "postgresql://teimerr:teimerr@localhost:5432/teimerr"
# Nothing listens on port 1, so connecting fails at once.
UNREACHABLE_DATABASE_URL = "postgresql://teimerr:teimerr@127.0.0.1:1/teimerr"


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


def make_settings(database_url: str, **overrides: Any) -> Settings:
    return Settings(database_url=database_url, **overrides)


class LogCapture:
    def __init__(self) -> None:
        self.stream = io.StringIO()

    def records(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.stream.getvalue().splitlines()]

    def events(self, event: str) -> list[dict[str, Any]]:
        return [record for record in self.records() if record["event"] == event]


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
