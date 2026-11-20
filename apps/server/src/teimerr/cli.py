"""The `teimerr` command.

`teimerr migrate` brings the database schema up to date; run it before `web`
and `worker` after every upgrade. `teimerr web` serves the API, and `teimerr
worker` runs the background jobs. `teimerr setup-code` prints a code that
opens /setup, for an instance whose login provider stopped working.
"""

import argparse
import asyncio
import sys

import structlog
import uvicorn
from pydantic import ValidationError

from teimerr import SERVER_VERSION
from teimerr.db.database import Database, create_db_engine
from teimerr.db.migrate import DatabaseFromNewerReleaseError, upgrade
from teimerr.observability.error_tracking import init_error_tracking
from teimerr.observability.logs import configure_logging
from teimerr.services import setup
from teimerr.settings import MissingSecretKeyError, Settings
from teimerr.web.app import Server, create_app
from teimerr.web.routes.server_info import API_VERSIONS, MIN_APP_VERSION
from teimerr.worker import run as run_worker

# Settings are invalid or missing: the same exit code argparse uses for bad usage.
EXIT_BAD_SETTINGS = 2
# uvicorn's exit code when the server fails to start.
EXIT_STARTUP_FAILED = 3
# `migrate` met a database that a newer release migrated (decision 0034).
EXIT_DATABASE_FROM_NEWER_RELEASE = 4
# On shutdown, open requests get this long to finish before they are cut.
_GRACEFUL_SHUTDOWN_SECONDS = 5

log = structlog.stdlib.get_logger(__name__)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="teimerr", description=__doc__)
    parser.add_argument("--version", action="version", version=version_line())
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("web", help="serve the API")
    web.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 inside a container")
    web.add_argument("--port", type=int, default=8000)
    commands.add_parser("worker", help="run the background jobs")
    commands.add_parser("migrate", help="bring the database schema up to date")
    commands.add_parser(
        "setup-code", help="print a one-time code that opens /setup, e.g. when locked out"
    )
    args = parser.parse_args(argv)

    settings = _load_settings()
    if args.command != "migrate" and settings.secret_key is None:
        sys.stderr.write(f"Invalid settings in the environment:\n  {MissingSecretKeyError()}\n")
        raise SystemExit(EXIT_BAD_SETTINGS)
    configure_logging(settings.log_level, settings.log_format)
    init_error_tracking(settings)
    if args.command == "migrate":
        _migrate(settings)
        return
    if args.command == "setup-code":
        asyncio.run(_print_setup_code(settings))
        return
    if args.command == "worker":
        asyncio.run(run_worker(settings))
        return
    app = create_app(settings)
    config = uvicorn.Config(
        app,
        host=args.host,
        port=args.port,
        log_config=None,  # configure_logging owns logging
        access_log=False,  # RequestContextMiddleware writes the access log
        server_header=False,
        timeout_graceful_shutdown=_GRACEFUL_SHUTDOWN_SECONDS,
        # The client address and scheme come from X-Forwarded-* only when the
        # request comes through one of these proxies; rate limits count by it.
        proxy_headers=True,
        forwarded_allow_ips=settings.trusted_proxies,
    )
    server = Server(config, app)
    server.run()
    if not server.started:
        raise SystemExit(EXIT_STARTUP_FAILED)


def version_line() -> str:
    """The server's release and which apps work with it. Release notes start with it."""
    return (
        f"Teimerr server {SERVER_VERSION}: API {', '.join(API_VERSIONS)}, "
        f"for apps {MIN_APP_VERSION} and newer"
    )


def _migrate(settings: Settings) -> None:
    try:
        upgrade(settings.sqlalchemy_url)
    except DatabaseFromNewerReleaseError as error:
        log.error(
            "database_from_newer_release",
            revision=error.revision,
            hint=(
                "A newer release of Teimerr migrated this database, and going back isn't "
                "supported. Run that release or a later one, or restore a backup taken "
                "before the upgrade."
            ),
        )
        raise SystemExit(EXIT_DATABASE_FROM_NEWER_RELEASE) from None


async def _print_setup_code(settings: Settings) -> None:
    """Shell access already means control of the instance, so this opens no new way in."""
    database = Database(create_db_engine(settings))
    try:
        async with database.system_session() as db:
            issued = await setup.issue(db, "cli")
    finally:
        await database.dispose()
    sys.stdout.write(
        f"Open {settings.base_url}/setup and enter this code:\n\n    {issued.code}\n\n"
        f"It works once, until {issued.expires_at:%Y-%m-%d %H:%M %Z}. Whoever finishes "
        "setup with it becomes an admin.\n"
    )


def _load_settings() -> Settings:
    try:
        return Settings.from_env()
    except ValidationError as error:
        lines = [f"  {'.'.join(map(str, e['loc'])).upper()}: {e['msg']}" for e in error.errors()]
        sys.stderr.write("Invalid settings in the environment:\n" + "\n".join(lines) + "\n")
        sys.stderr.write("docs/configuration.md lists every setting.\n")
        raise SystemExit(EXIT_BAD_SETTINGS) from None
