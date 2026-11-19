"""Helpers that tests import. Fixtures live in conftest.py, which pytest loads itself.

pytest puts this folder on the path (`pythonpath` in pyproject.toml), so a test
in any subfolder imports these as `from support import …`.
"""

import asyncio
import base64
import contextlib
import hashlib
import io
import json
import secrets
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit
from uuid import UUID

import anyio
import httpx2
import psycopg
import uvicorn
from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey
from psycopg import sql
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import make_url

from teimerr import jobs
from teimerr.db.database import Database, create_db_engine
from teimerr.db.models import Client, UserRole
from teimerr.services import accounts, login_providers, sessions, tokens
from teimerr.services.accounts import Identity
from teimerr.services.keys import InstanceKeys
from teimerr.services.login_providers import ProviderConfig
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


# Tests run against https://testserver, so the flow cookie's Secure flag holds.
TEST_BASE_URL = "https://testserver"
TEST_SECRET_KEY = "test-secret-key-that-is-long-enough-1234"  # noqa: S105 - test value


def make_settings(database_url: str, **overrides: Any) -> Settings:
    return Settings.model_validate(
        {
            "database_url": database_url,
            "secret_key": TEST_SECRET_KEY,
            "base_url": TEST_BASE_URL,
            **overrides,
        }
    )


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


def random_client_address() -> tuple[str, int]:
    """A client address of its own, so per-address rate limits don't carry over between tests."""
    octets = [secrets.randbelow(256), secrets.randbelow(256), 1 + secrets.randbelow(254)]
    return (f"10.{octets[0]}.{octets[1]}.{octets[2]}", 50000)


# A login provider for tests, answering where Google would: discovery, keys, and
# the token endpoint. The browser's visit to Google is `FakeGoogle.consent`.


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge.rstrip(b"=").decode()


@dataclass
class _PendingCode:
    claims: dict[str, Any]
    client_id: str
    redirect_uri: str
    code_challenge: str


@dataclass
class FakeGoogle:
    client_id: str = "fake-client.apps.googleusercontent.com"
    client_secret: str = "fake-client-secret"  # noqa: S105 - test value
    issuer: str = "https://accounts.google.com"
    # Where the browser goes to sign in. The e2e server points it at a page of its own.
    authorization_endpoint: str = "https://accounts.google.com/o/oauth2/v2/auth"
    reachable: bool = True
    requests: list[str] = field(default_factory=list[str])
    _key: RSAKey = field(default_factory=lambda: _FAKE_GOOGLE_KEY)
    _codes: dict[str, _PendingCode] = field(default_factory=dict[str, _PendingCode])

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self._handle)

    def consent(
        self,
        authorization_url: str,
        *,
        sub: str,
        email: str | None = None,
        email_verified: bool = True,
        name: str | None = "Ada",
        nonce: str | None = None,
    ) -> str:
        """The person signs in at Google; the path on Teimerr that Google sends them back to."""
        query = dict(parse_qsl(urlsplit(authorization_url).query))
        assert query["code_challenge_method"] == "S256"
        assert query["scope"] == "openid email profile"
        code = secrets.token_urlsafe(16)
        claims: dict[str, Any] = {
            "sub": sub,
            "email": email if email is not None else f"{sub}@example.com",
            "email_verified": email_verified,
            "name": name,
            "nonce": nonce if nonce is not None else query["nonce"],
        }
        self._codes[code] = _PendingCode(
            claims=claims,
            client_id=query["client_id"],
            redirect_uri=query["redirect_uri"],
            code_challenge=query["code_challenge"],
        )
        redirect = urlsplit(query["redirect_uri"])
        return f"{redirect.path}?{urlencode({'code': code, 'state': query['state']})}"

    def deny(self, authorization_url: str) -> str:
        """The person cancels at Google."""
        query = dict(parse_qsl(urlsplit(authorization_url).query))
        redirect = urlsplit(query["redirect_uri"])
        return f"{redirect.path}?{urlencode({'error': 'access_denied', 'state': query['state']})}"

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        if not self.reachable:
            raise httpx2.ConnectError("unreachable", request=request)
        self.requests.append(request.url.path)
        match request.url.path:
            case "/.well-known/openid-configuration":
                return httpx2.Response(
                    200,
                    json={
                        "issuer": self.issuer,
                        "authorization_endpoint": self.authorization_endpoint,
                        "token_endpoint": "https://oauth2.googleapis.com/token",
                        "jwks_uri": "https://www.googleapis.com/oauth2/v3/certs",
                        "id_token_signing_alg_values_supported": ["RS256"],
                    },
                )
            case "/oauth2/v3/certs":
                return httpx2.Response(200, json=KeySet([self._key]).as_dict(private=False))
            case "/token":
                return self._token(request)
            case _:
                return httpx2.Response(404)

    def _token(self, request: httpx2.Request) -> httpx2.Response:
        form = dict(parse_qsl(request.content.decode()))
        pending = self._codes.pop(form.get("code", ""), None)
        if pending is None:
            return httpx2.Response(400, json={"error": "invalid_grant"})
        authorization = request.headers.get("authorization", "")
        expected = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        verifier = form.get("code_verifier", "")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        if (
            authorization != f"Basic {expected}"
            or pending.client_id != self.client_id
            or form.get("redirect_uri") != pending.redirect_uri
            or challenge.rstrip(b"=").decode() != pending.code_challenge
        ):
            return httpx2.Response(400, json={"error": "invalid_grant"})
        now = int(time.time())
        claims = {
            "iss": self.issuer,
            "aud": self.client_id,
            "iat": now,
            "exp": now + 3600,
            **{key: value for key, value in pending.claims.items() if value is not None},
        }
        id_token = jwt.encode({"alg": "RS256", "kid": "fake"}, claims, self._key)
        return httpx2.Response(
            200,
            json={
                "access_token": secrets.token_urlsafe(16),
                "token_type": "Bearer",
                "expires_in": 3600,
                "scope": "openid email profile",
                "id_token": id_token,
            },
        )


_FAKE_GOOGLE_KEY = RSAKey.generate_key(2048, parameters={"kid": "fake"})


@dataclass
class FakeExpo:
    """Expo's push API. Tokens in `devices` reach a phone; others are DeviceNotRegistered.

    `ticket_errors` and `receipt_errors` fail a token's ticket or its receipt
    with an error code. `outages` are status codes answered, in turn, before
    the next request goes through; `reachable` False fails every connection,
    and `lose_answers` handles each request but times out before answering.
    Its error messages quote the token, as Expo's do.
    """

    devices: set[str] = field(default_factory=set[str])
    ticket_errors: dict[str, str] = field(default_factory=dict[str, str])
    receipt_errors: dict[str, str] = field(default_factory=dict[str, str])
    outages: list[int] = field(default_factory=list[int])
    reachable: bool = True
    lose_answers: bool = False
    sent: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    receipt_requests: list[list[str]] = field(default_factory=list[list[str]])
    _receipts: dict[str, str] = field(default_factory=dict[str, str])

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self._handle)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        if not self.reachable:
            raise httpx2.ConnectError("unreachable", request=request)
        if self.outages:
            return httpx2.Response(
                self.outages.pop(0), json={"errors": [{"code": "BUSY", "message": "Try later"}]}
            )
        match (request.url.host, request.url.path):
            case ("exp.host", "/--/api/v2/push/send"):
                response = self._send(json.loads(request.content))
            case ("exp.host", "/--/api/v2/push/getReceipts"):
                response = self._get_receipts(json.loads(request.content)["ids"])
            case _:
                response = httpx2.Response(404)
        if self.lose_answers:
            raise httpx2.ReadTimeout("no answer", request=request)
        return response

    def _send(self, messages: list[dict[str, Any]]) -> httpx2.Response:
        tickets: list[dict[str, Any]] = []
        for message in messages:
            self.sent.append(message)
            token = message["to"]
            error = self.ticket_errors.get(token)
            if error is None and token not in self.devices:
                error = "DeviceNotRegistered"
            if error is not None:
                tickets.append(self._error(token, error))
                continue
            receipt_id = str(uuid.uuid4())
            self._receipts[receipt_id] = token
            tickets.append({"status": "ok", "id": receipt_id})
        return httpx2.Response(200, json={"data": tickets})

    def _get_receipts(self, ids: list[str]) -> httpx2.Response:
        self.receipt_requests.append(ids)
        answers: dict[str, Any] = {}
        for receipt_id in ids:
            token = self._receipts.get(receipt_id)
            if token is None:
                continue
            error = self.receipt_errors.get(token)
            answers[receipt_id] = {"status": "ok"} if error is None else self._error(token, error)
        return httpx2.Response(200, json={"data": answers})

    @staticmethod
    def _error(token: str, error: str) -> dict[str, Any]:
        return {
            "status": "error",
            "message": f'"{token}" is not a registered push notification recipient',
            "details": {"error": error, "expoPushToken": token},
        }


def with_database[T](url: str, work: Callable[[Database], Awaitable[T]]) -> T:
    """Run async database work from a sync test, on a connection pool of its own."""

    async def run() -> T:
        database = Database(create_db_engine(make_settings(url)))
        try:
            return await work(database)
        finally:
            await database.dispose()

    return anyio.run(run)


def identity(sub: str, *, email: str | None = None, verified: bool = True) -> Identity:
    return Identity(
        provider="google",
        issuer="https://accounts.google.com",
        subject=sub,
        email=email if email is not None else f"{sub}@example.com",
        email_verified=verified,
        name="Ada",
    )


async def add_user(database: Database, sub: str, role: UserRole = "member") -> UUID:
    """A user who signs in with Google as `sub`."""
    async with database.system_session() as db:
        return await accounts.create_user(db, identity(sub), role=role)


@dataclass(frozen=True)
class SignedIn:
    user_id: UUID
    session_id: UUID
    access_token: str
    refresh_token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


async def sign_in_directly(
    database: Database, settings: Settings, user_id: UUID, client: Client = "ios"
) -> SignedIn:
    """A device session and its tokens, made the way /oauth/token makes them."""
    session_id = uuid.uuid7()
    refresh_token = tokens.new_secret()
    async with database.system_session() as db:
        await sessions.create_session(
            db,
            session_id=session_id,
            user_id=user_id,
            client=client,
            device_name="Test phone",
            refresh_token=refresh_token,
        )
    access_token = tokens.issue_access_token(
        InstanceKeys.from_settings(settings),
        settings.base_url,
        user_id=user_id,
        session_id=session_id,
        client_id=f"teimerr-{client}",
    )
    return SignedIn(user_id, session_id, access_token, refresh_token)


async def save_google(database: Database, settings: Settings, google: FakeGoogle) -> None:
    config = ProviderConfig("google", google.client_id, google.client_secret)
    async with database.system_session() as db:
        await login_providers.save(
            db, InstanceKeys.from_settings(settings), config, updated_by=None
        )


# The app's side of signing in: PKCE, the trip through the browser, the code swap.

NATIVE_CLIENT = ("teimerr-ios", "teimerr://auth")
WEB_CLIENT = ("teimerr-web", f"{TEST_BASE_URL}/auth")


def authorize_params(
    challenge: str, client: tuple[str, str] = NATIVE_CLIENT, **extra: str
) -> dict[str, str]:
    client_id, redirect_uri = client
    return {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": "app-state",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "login_method": "google",
        **extra,
    }


def browser_sign_in(
    browser: TestClient,
    google: FakeGoogle,
    *,
    sub: str,
    client: tuple[str, str] = NATIVE_CLIENT,
    email: str | None = None,
    email_verified: bool = True,
    **extra: str,
) -> tuple[str, str]:
    """Sign in through the browser. The redirect back to the app, and the PKCE verifier."""
    verifier, challenge = pkce_pair()
    to_google = browser.get("/oauth/authorize", params=authorize_params(challenge, client, **extra))
    assert to_google.status_code == 302, to_google.text
    assert to_google.headers["location"].startswith("https://accounts.google.com/")
    back = browser.get(
        google.consent(
            to_google.headers["location"], sub=sub, email=email, email_verified=email_verified
        )
    )
    assert back.status_code == 302, back.text
    return back.headers["location"], verifier


def redirect_params(location: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(location).query))


def swap_code(
    client: TestClient, location: str, verifier: str, app: tuple[str, str] = NATIVE_CLIENT
) -> httpx2.Response:
    client_id, redirect_uri = app
    return client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": redirect_params(location)["code"],
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
            "device_name": "Ada's phone",
        },
    )


def refresh(
    client: TestClient, refresh_token: str | None, client_id: str = "teimerr-ios"
) -> httpx2.Response:
    data = {"grant_type": "refresh_token", "client_id": client_id}
    if refresh_token is not None:
        data["refresh_token"] = refresh_token
    return client.post("/oauth/token", data=data)


# The job queue.


@asynccontextmanager
async def running_worker(
    settings: Settings, database: Database, http_transport: httpx2.AsyncBaseTransport | None = None
) -> AsyncGenerator[None]:
    """A worker in the background of this test, stopped when the block ends."""
    worker = asyncio.create_task(
        jobs.run_worker(settings, database, signals=False, http_transport=http_transport)
    )
    try:
        yield
    finally:
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker


async def eventually(check: Callable[[], bool], within: float = 10) -> None:
    """Wait until `check` is true; TimeoutError after `within` seconds."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within
    while True:
        if check():
            return
        if loop.time() > deadline:
            raise TimeoutError
        await asyncio.sleep(0.05)


async def run_until_idle(
    settings: Settings, database: Database, http_transport: httpx2.AsyncBaseTransport | None = None
) -> None:
    """Run the jobs that are due, then return."""
    await jobs.run_worker(
        settings, database, until_idle=True, signals=False, http_transport=http_transport
    )


@dataclass(frozen=True)
class QueuedJob:
    id: int
    task_name: str
    status: str
    args: dict[str, Any]
    lock: str | None
    queueing_lock: str | None
    attempts: int
    due_in: float
    """Seconds until the job may run; negative once it may."""


def queued_jobs(url: str, task_name: str | None = None, *, system: bool = False) -> list[QueuedJob]:
    """The jobs in the queue, oldest first, read as the database owner.

    Without a task name, the worker's system jobs are left out unless `system`:
    a worker queues them as a minute turns, so a test would otherwise see
    them only when a minute turned while it ran.
    """
    left_out = [] if system or task_name is not None else [j.name for j in jobs.system_jobs()]
    with psycopg.connect(url) as conn:
        rows = conn.execute(
            """
            SELECT id, task_name, status::text, args, lock, queueing_lock, attempts,
                   extract(epoch FROM coalesce(scheduled_at, now()) - now())::float
            FROM procrastinate.procrastinate_jobs
            WHERE (%(task_name)s::text IS NULL OR task_name = %(task_name)s)
              AND task_name <> ALL(%(left_out)s::text[])
            ORDER BY id
            """,
            {"task_name": task_name, "left_out": left_out},
        ).fetchall()
    return [QueuedJob(*row) for row in rows]


# Responses that stream: TestClient waits for a response to end, so these run
# on a real server.


@asynccontextmanager
async def serving(app: FastAPI) -> AsyncGenerator[str]:
    """Serve the app with uvicorn on a free local port; its base URL."""
    config = uvicorn.Config(
        app, host="127.0.0.1", port=0, log_config=None, timeout_graceful_shutdown=1
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    try:
        await eventually(lambda: server.started or task.done())
        assert server.started, "uvicorn didn't start"
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task


class EventStream:
    """The events of a server-sent event stream, as the JSON objects in their data."""

    def __init__(self, response: httpx2.Response) -> None:
        self.response = response
        self._lines = response.aiter_lines()

    async def next(self, within: float = 5) -> dict[str, Any] | None:
        """The next event, or None once the server closed the stream. Skips comments."""
        async with asyncio.timeout(within):
            data: list[str] = []
            async for line in self._lines:
                if line.startswith("data: "):
                    data.append(line.removeprefix("data: "))
                elif line == "" and data:
                    return json.loads("\n".join(data))
            return None


def make_due(url: str) -> None:
    """Let every waiting job run now: those delayed, and those waiting to be retried."""
    with psycopg.connect(url) as conn:
        # Procrastinate's triggers name its tables without a schema.
        conn.execute("SET search_path = procrastinate")
        conn.execute("UPDATE procrastinate_jobs SET scheduled_at = now() WHERE status = 'todo'")


def stall(url: str, job_id: int) -> None:
    """Make a job look like it was running on a worker that died."""
    with psycopg.connect(url) as conn:
        conn.execute("SET search_path = procrastinate")
        worker_id = conn.execute(
            "INSERT INTO procrastinate_workers (last_heartbeat) "
            "VALUES (now() - interval '1 hour') RETURNING id"
        ).fetchone()
        assert worker_id is not None
        conn.execute(
            "UPDATE procrastinate_jobs SET status = 'doing', worker_id = %s WHERE id = %s",
            (worker_id[0], job_id),
        )
