"""A Teimerr server for the web app's Playwright tests (apps/app/e2e).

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
"""

import argparse
import asyncio
import html
import os
import secrets
import signal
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

_CHOOSER = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Choose an account · Fake Google</title></head>
<body>
  <h1>Choose an account</h1>
  <form method="post" action="/__e2e/google/consent">
    <input type="hidden" name="url" value="{url}">
    <label>Account <input name="sub" autocomplete="off"></label>
    <button type="submit" name="choice" value="continue">Continue</button>
    <button type="submit" name="choice" value="cancel">Cancel</button>
  </form>
</body></html>
"""


def build_app(settings: Settings, google: FakeGoogle, database: Database) -> FastAPI:
    app = create_app(settings, provider_transport=google.transport())
    router = APIRouter(prefix="/__e2e", include_in_schema=False)

    @router.get("/google/auth", response_class=HTMLResponse)
    async def google_account_chooser(request: Request) -> str:
        """Google's account chooser: the test types which account signs in."""
        return _CHOOSER.format(url=html.escape(str(request.url), quote=True))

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
    parser.add_argument("--port", type=int, default=8082)
    parser.add_argument("--web-app", type=Path, required=True)
    args = parser.parse_args()

    # uvicorn shuts down on SIGTERM (Playwright's), then raises it again. Exit
    # through Python on it, so the database below is dropped.
    signal.signal(signal.SIGTERM, _exit)
    server_url = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)
    url = create_database(server_url)
    try:
        upgrade(make_settings(url).sqlalchemy_url)
        base_url = f"http://localhost:{args.port}"
        settings = make_settings(
            url, base_url=base_url, web_app_dir=args.web_app.resolve(), log_format="console"
        )
        configure_logging("WARNING", "console")
        google = FakeGoogle(authorization_endpoint=f"{base_url}/__e2e/google/auth")
        asyncio.run(_serve(settings, google, args.port))
    finally:
        drop_database(server_url, url)


def _exit(_signal: int, _frame: object) -> None:
    raise SystemExit(0)


async def _serve(settings: Settings, google: FakeGoogle, port: int) -> None:
    database = Database(create_db_engine(settings))
    try:
        await save_google(database, settings, google)
        app = build_app(settings, google, database)
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, access_log=False)
        await Server(config, app).serve()
    finally:
        await database.dispose()


if __name__ == "__main__":
    main()
