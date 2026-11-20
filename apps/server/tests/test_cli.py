"""The `teimerr` commands, run the way a container runs them."""

import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import uuid

import httpx2
import psycopg
import pytest

from support import (
    TEST_BASE_URL,
    TEST_SECRET_KEY,
    add_user,
    create_database,
    drop_database,
    make_settings,
    queued_jobs,
    sign_in_directly,
    with_database,
)
from teimerr import SERVER_VERSION
from teimerr.db.database import Database
from teimerr.web.routes.server_info import MIN_APP_VERSION

STARTUP_TIMEOUT_SECONDS = 20


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def _run_teimerr(*args: str, env: dict[str, str]) -> subprocess.Popen[str]:
    return subprocess.Popen(  # noqa: S603 - fixed arguments
        [sys.executable, "-m", "teimerr", *args],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _wait_for_web(process: subprocess.Popen[str], port: int) -> httpx2.Response:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while True:
        try:
            return httpx2.get(f"http://127.0.0.1:{port}/api/server-info")
        except httpx2.ConnectError:
            if time.monotonic() > deadline or process.poll() is not None:
                raise
            time.sleep(0.1)


@pytest.mark.db
def test_web_serves_the_api_and_logs_only_json(migrated_database_url: str) -> None:
    port = _free_port()
    env = {**os.environ, "DATABASE_URL": migrated_database_url, "SECRET_KEY": TEST_SECRET_KEY}
    process = _run_teimerr("web", "--port", str(port), env=env)
    try:
        response = _wait_for_web(process, port)
        assert response.status_code == 200
    finally:
        process.terminate()
        _, stderr = process.communicate(timeout=10)

    lines = [json.loads(line) for line in stderr.splitlines() if line]
    events = {(line["logger"], line["event"].split(" on ")[0]) for line in lines}
    assert ("uvicorn.error", "Uvicorn running") in events
    assert ("teimerr.web.request_context", "request") in events


@pytest.mark.db
def test_web_ends_event_streams_at_once_on_sigterm(migrated_database_url: str) -> None:
    settings = make_settings(migrated_database_url)

    async def signed_in(database: Database) -> dict[str, str]:
        user_id = await add_user(database, f"sigterm-{uuid.uuid4().hex}")
        return (await sign_in_directly(database, settings, user_id)).headers

    headers = with_database(migrated_database_url, signed_in)
    port = _free_port()
    env = {
        **os.environ,
        "DATABASE_URL": migrated_database_url,
        "SECRET_KEY": TEST_SECRET_KEY,
        "BASE_URL": TEST_BASE_URL,
    }
    process = _run_teimerr("web", "--port", str(port), env=env)
    ended_after = None
    try:
        _wait_for_web(process, port)
        url = f"http://127.0.0.1:{port}/api/v1/events"
        with httpx2.stream("GET", url, headers=headers, timeout=10) as response:
            lines = response.iter_lines()
            assert next(line for line in lines if line.startswith("data:")) == (
                'data: {"type":"ready"}'
            )
            process.send_signal(signal.SIGTERM)
            started = time.monotonic()
            for _ in lines:
                pass
            ended_after = time.monotonic() - started
    finally:
        if ended_after is None:
            process.send_signal(signal.SIGTERM)
        _, stderr = process.communicate(timeout=20)

    assert ended_after is not None
    assert ended_after < 2, f"the stream ended {ended_after:.1f} s after SIGTERM"
    # uvicorn shuts down cleanly, then raises the signal again for the exit status.
    assert process.returncode == -signal.SIGTERM, stderr
    lines = [json.loads(line) for line in stderr.splitlines() if line]
    assert [line for line in lines if line["level"] == "error"] == []
    assert any(line["event"].startswith("Finished server process") for line in lines)


def _migrate(url: str) -> tuple[int, list[str]]:
    """Runs `teimerr migrate`; returns the exit code and the logged events."""
    # No SECRET_KEY: migrations don't need it (decision 0020).
    process = _run_teimerr("migrate", env={**os.environ, "DATABASE_URL": url})
    _, stderr = process.communicate(timeout=60)
    return process.returncode, [str(json.loads(line)["event"]) for line in stderr.splitlines()]


@pytest.mark.db
def test_migrate_brings_a_fresh_database_up_to_date(database_url: str) -> None:
    url = create_database(database_url)
    try:
        first_code, first_events = _migrate(url)
        second_code, second_events = _migrate(url)
    finally:
        drop_database(database_url, url)

    assert (first_code, second_code) == (0, 0)
    assert any(event.startswith("Running upgrade") for event in first_events), first_events
    assert not any(event.startswith("Running upgrade") for event in second_events)


@pytest.mark.db
def test_migrate_explains_a_database_from_a_newer_release(database_url: str) -> None:
    """Going back to an older release stops at `migrate` (decision 0034), with a way out."""
    url = create_database(database_url)
    try:
        assert _migrate(url)[0] == 0
        with psycopg.connect(url, autocommit=True) as connection:
            connection.execute("UPDATE alembic_version SET version_num = '9999'")
        process = _run_teimerr("migrate", env={**os.environ, "DATABASE_URL": url})
        _, stderr = process.communicate(timeout=60)
    finally:
        drop_database(database_url, url)

    assert process.returncode == 4
    assert "Traceback" not in stderr
    errors = [line for line in map(json.loads, stderr.splitlines()) if line["level"] == "error"]
    assert [(line["event"], line["revision"]) for line in errors] == [
        ("database_from_newer_release", "9999")
    ]
    assert "restore a backup" in errors[0]["hint"]


def test_version_names_the_api_and_the_oldest_app_without_settings() -> None:
    process = _run_teimerr("--version", env={"PATH": os.environ["PATH"]})
    stdout, _ = process.communicate(timeout=30)

    assert process.returncode == 0
    assert (
        stdout == f"Teimerr server {SERVER_VERSION}: API v1, for apps {MIN_APP_VERSION} and newer\n"
    )


def test_web_explains_missing_settings_without_a_traceback() -> None:
    process = _run_teimerr("web", env=dict(os.environ))
    _, stderr = process.communicate(timeout=30)

    assert process.returncode == 2
    assert "DATABASE_URL: Field required" in stderr
    assert "Traceback" not in stderr


def test_web_does_not_print_the_database_password() -> None:
    env = {**os.environ, "DATABASE_URL": "mysql://teimerr:hunter2@db/teimerr"}
    process = _run_teimerr("web", env=env)
    _, stderr = process.communicate(timeout=30)

    assert process.returncode == 2
    assert "DATABASE_URL" in stderr
    assert "hunter2" not in stderr


@pytest.mark.db
def test_setup_code_prints_a_code_that_opens_setup(migrated_database_url: str) -> None:
    env = {
        **os.environ,
        "DATABASE_URL": migrated_database_url,
        "SECRET_KEY": TEST_SECRET_KEY,
        "BASE_URL": "https://teimerr.example",
    }
    process = _run_teimerr("setup-code", env=env)
    stdout, _ = process.communicate(timeout=60)

    assert process.returncode == 0
    assert "Open https://teimerr.example/setup and enter this code" in stdout
    code = next(line.strip() for line in stdout.splitlines() if line.startswith("    "))
    assert re.fullmatch(r"[0-9A-Z]{5}(-[0-9A-Z]{5}){3}", code)


@pytest.mark.parametrize("command", ["web", "worker", "setup-code"])
def test_every_command_but_migrate_needs_the_secret_key(command: str) -> None:
    env = {k: v for k, v in os.environ.items() if k != "SECRET_KEY"}
    process = _run_teimerr(command, env={**env, "DATABASE_URL": "postgresql://u@db/teimerr"})
    _, stderr = process.communicate(timeout=30)

    assert process.returncode == 2
    assert "SECRET_KEY is required" in stderr


@pytest.mark.db
def test_worker_runs_the_system_jobs_and_stops_on_sigterm(fresh_url: str) -> None:
    env = {**os.environ, "DATABASE_URL": fresh_url, "SECRET_KEY": TEST_SECRET_KEY}
    process = _run_teimerr("worker", env=env)
    try:
        # The per-minute system jobs are due at once. Successful jobs are deleted.
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
        while not _system_jobs_ran(fresh_url):
            assert process.poll() is None, process.communicate()[1]
            assert time.monotonic() < deadline, "the worker ran no system job"
            time.sleep(0.2)
    finally:
        process.send_signal(signal.SIGTERM)
        _, stderr = process.communicate(timeout=20)

    assert process.returncode == 0, stderr
    events = [json.loads(line)["event"] for line in stderr.splitlines() if line]
    assert "worker_started" in events
    assert any(event.startswith("Stopped worker") for event in events), events


def _system_jobs_ran(url: str) -> bool:
    """Whether fan_out was queued and is gone again: deleted, because it succeeded."""
    with psycopg.connect(url) as conn:
        deferred = conn.execute(
            "SELECT count(*) FROM procrastinate.procrastinate_periodic_defers "
            "WHERE task_name = 'fan_out'"
        ).fetchone()
    return deferred is not None and deferred[0] > 0 and queued_jobs(url, "fan_out") == []
