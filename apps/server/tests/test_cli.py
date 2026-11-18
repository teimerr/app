"""`teimerr web`, run the way a container runs it."""

import json
import os
import socket
import subprocess
import sys
import time

import httpx2
import pytest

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


@pytest.mark.db
def test_web_serves_the_api_and_logs_only_json(database_url: str) -> None:
    port = _free_port()
    process = _run_teimerr(
        "web", "--port", str(port), env={**os.environ, "DATABASE_URL": database_url}
    )
    try:
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
        while True:
            try:
                response = httpx2.get(f"http://127.0.0.1:{port}/api/server-info")
                break
            except httpx2.ConnectError:
                if time.monotonic() > deadline or process.poll() is not None:
                    raise
                time.sleep(0.1)
        assert response.status_code == 200
    finally:
        process.terminate()
        _, stderr = process.communicate(timeout=10)

    lines = [json.loads(line) for line in stderr.splitlines() if line]
    events = {(line["logger"], line["event"].split(" on ")[0]) for line in lines}
    assert ("uvicorn.error", "Uvicorn running") in events
    assert ("teimerr.request_context", "request") in events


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
