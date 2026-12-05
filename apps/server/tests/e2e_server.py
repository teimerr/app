"""A Teimerr server for browser development and Playwright tests (apps/app/e2e).

Playwright starts it (apps/app/playwright.config.ts). It serves the exported
web app and the API on one origin, as a real instance does (WEB_APP_DIR), on
a database of its own that it drops when it stops. Google is `FakeGoogle`:
the server's calls to Google go to it in process, and the browser's visit to
Google's account chooser goes to a page under /__e2e/google/ that asks which
account to sign in as. The instance starts with that Google saved as its
login provider, so sign-in works in any test order; setup tests save it again.

Routes under /__e2e/ exist only here, for what a test would otherwise read
from the server's log or a database: setup codes and invite links.

    uv run python apps/server/tests/e2e_server.py --port 8082 --web-app apps/app/dist

`pnpm dev` runs the same API behind Metro for Fast Refresh, with a local admin.
"""

import argparse
import asyncio
import html
import os
import secrets
import signal
import socket
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from typing import Annotated

import uvicorn
from fastapi import APIRouter, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

# Python puts this script's folder on the path, so support.py imports as in the tests.
from support import (
    DEFAULT_TEST_DATABASE_URL,
    FakeGoogle,
    add_user,
    create_database,
    drop_database,
    make_settings,
    save_google,
)
from teimerr.db.database import Database, create_db_engine
from teimerr.db.migrate import upgrade
from teimerr.observability.logs import configure_logging
from teimerr.services import invites, setup
from teimerr.settings import Settings
from teimerr.web.app import Server, create_app
from teimerr.web.routes.v1.admin import invite_url
from teimerr.web.theme import THEME

_CHOOSER = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Choose a test account · Teimerr</title>
  <style>
    {theme}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 20px; min-height: 100vh; display: grid; place-items: center;
            background: var(--background); color: var(--foreground); }}
    main {{ width: 100%; max-width: 26rem; padding: 24px; background: var(--card);
            border: 1px solid var(--border); border-radius: 24px; }}
    h1 {{ margin: 0; font-size: 1.6rem; font-weight: 600; }}
    p {{ margin: 12px 0 20px; color: var(--muted-foreground); line-height: 1.5; }}
    form, label {{ display: grid; gap: 12px; }}
    input, button {{ font: inherit; color: inherit; }}
    input {{ min-height: 48px; padding: 0 12px; border: 1px solid var(--input);
             border-radius: 8px; background: var(--background); }}
    .actions {{ display: flex; flex-wrap: wrap; justify-content: center; gap: 12px; }}
    button {{ min-height: 44px; padding: 0 20px; border: 0;
              border-radius: 100px; background: transparent; cursor: pointer; }}
    .continue {{ background: var(--primary); color: var(--primary-foreground); }}
    @media (hover: hover) {{
      button:hover {{ background: var(--accent); }}
      .continue:hover {{ background: color-mix(in srgb, var(--primary) 90%, transparent); }}
    }}
    button:active {{ background: var(--accent); }}
    .continue:active {{ background: color-mix(in srgb, var(--primary) 85%, transparent); }}
    :focus-visible {{ outline: 2px solid var(--primary); outline-offset: 2px; }}
  </style>
</head>
<body>
  <main>
    <h1>Choose a test account</h1>
    <p>This page simulates Google sign-in for your local Teimerr instance.</p>
    <form method="post" action="/__e2e/google/consent">
      <input type="hidden" name="url" value="{url}">
      <label>Test account <input name="sub" value="{account}" autocomplete="off"></label>
      <div class="actions">
        <button type="submit" form="cancel" name="choice" value="cancel">Cancel</button>
        <button type="submit" name="choice" value="continue" class="continue">Continue</button>
      </div>
    </form>
    <!-- Continue is the account form's default submit button when Enter is pressed. -->
    <form id="cancel" method="post" action="/__e2e/google/consent">
      <input type="hidden" name="url" value="{url}">
    </form>
  </main>
</body></html>
"""


DEV_ACCOUNT = "dev"
APP_DIR = Path(__file__).resolve().parents[2] / "app"


def build_app(
    settings: Settings, google: FakeGoogle, database: Database, *, dev: bool = False
) -> FastAPI:
    app = create_app(settings, provider_transport=google.transport())
    router = APIRouter(prefix="/__e2e", include_in_schema=False)

    @router.get("/google/auth", response_class=HTMLResponse)
    async def google_account_chooser(request: Request) -> str:
        """Google's account chooser: the test types which account signs in."""
        return _CHOOSER.format(
            url=html.escape(str(request.url), quote=True),
            account=DEV_ACCOUNT if dev else "",
            theme=THEME.css(),
        )

    @router.post("/google/consent")
    async def google_consent(
        url: Annotated[str, Form()],
        choice: Annotated[str, Form()],
        sub: Annotated[str, Form()] = "",
    ) -> RedirectResponse:
        """Back to Teimerr's callback, as Google sends the person."""
        if choice == "cancel" or not sub:
            return RedirectResponse(google.deny(url), status_code=303)
        return RedirectResponse(google.consent(url, sub=sub), status_code=303)

    @router.post("/setup-code")
    async def setup_code() -> dict[str, str]:
        """What `teimerr setup-code` prints."""
        async with database.system_session() as db:
            issued = await setup.issue(db, "cli")
        return {"code": issued.code}

    @router.post("/invite")
    async def invite() -> dict[str, str]:
        """An invite link from an admin of its own."""
        inviter = await add_user(database, f"e2e-inviter-{secrets.token_hex(6)}", "admin")
        async with database.user_session(inviter) as db:
            _, code = await invites.create_invite(db, created_by=inviter, email=None)
        return {"code": code, "url": invite_url(settings.base_url, code)}

    app.include_router(router)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--web-app", type=Path, help="serve the exported web app for tests")
    mode.add_argument("--dev", action="store_true", help="serve the web app through Metro")
    args = parser.parse_args()
    port = args.port if args.port is not None else (8081 if args.dev else 8082)
    if not 1 <= port <= 65535:
        parser.error("--port must be between 1 and 65535")

    # uvicorn shuts down on SIGTERM (Playwright's), then raises it again. Exit
    # through Python on it, so the database below is dropped.
    signal.signal(signal.SIGTERM, _exit)
    server_url = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)
    url = create_database(server_url)
    try:
        upgrade(make_settings(url).sqlalchemy_url)
        base_url = f"http://localhost:{port}"
        settings = make_settings(
            url,
            base_url=base_url,
            web_app_dir=args.web_app.resolve() if args.web_app else None,
            log_format="console",
        )
        configure_logging("WARNING", "console")
        google = FakeGoogle(authorization_endpoint=f"{base_url}/__e2e/google/auth")
        asyncio.run(_serve(settings, google, port, dev=args.dev))
    finally:
        drop_database(server_url, url)


def _exit(_signal: int, _frame: object) -> None:
    raise SystemExit(0)


async def _serve(settings: Settings, google: FakeGoogle, port: int, *, dev: bool) -> None:
    database = Database(create_db_engine(settings))
    try:
        await save_google(database, settings, google)
        if dev:
            await add_user(database, DEV_ACCOUNT, "admin")
        app = build_app(settings, google, database, dev=dev)
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, access_log=False)
        server = Server(config, app)
        if dev:
            await _serve_with_metro(server, port)
        else:
            await server.serve()
    finally:
        await database.dispose()


async def _serve_with_metro(server: Server, web_port: int) -> None:
    # The pnpm shim also sets up Babel's resolution of Expo's presets.
    expo = APP_DIR / "node_modules" / ".bin" / ("expo.cmd" if sys.platform == "win32" else "expo")
    if not await asyncio.to_thread(expo.is_file):
        raise SystemExit("Run pnpm install to install Expo.")

    def stop(_signum: int, _frame: object) -> None:
        server.should_exit = True

    # Uvicorn replays signals after serving. Leave cleanup of Metro and Postgres to this process.
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    # Metro owns the browser port. Give the API an available loopback port.
    with socket.create_server(("127.0.0.1", 0)) as listener:
        metro = await asyncio.create_subprocess_exec(
            str(expo),
            "start",
            "--web",
            "--localhost",
            "--port",
            str(web_port),
            cwd=APP_DIR,
            env={
                **os.environ,
                "EXPO_OFFLINE": "1",
                "TEIMERR_DEV_API_PORT": str(listener.getsockname()[1]),
            },
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )

        async def watch_metro() -> int:
            code = await metro.wait()
            server.should_exit = True
            return code

        watcher = asyncio.create_task(watch_metro())
        sys.stdout.write(f"Open http://localhost:{web_port} and sign in as {DEV_ACCOUNT}.\n")
        sys.stdout.flush()
        try:
            await server.serve(sockets=[listener])
        finally:
            if metro.returncode is None:
                with suppress(ProcessLookupError):
                    metro.terminate()
                try:
                    await asyncio.wait_for(asyncio.shield(watcher), timeout=5)
                except TimeoutError:
                    with suppress(ProcessLookupError):
                        metro.kill()
            code = await watcher
        if code not in (0, -signal.SIGTERM):
            raise SystemExit(code if code > 0 else 1)


if __name__ == "__main__":
    main()
