"""The `teimerr` command.

`teimerr migrate` brings the database schema up to date; run it before `web`
after every upgrade. `teimerr web` serves the API. `worker` follows in 0.5.
"""

import argparse
import sys

import uvicorn
from pydantic import ValidationError

from teimerr.db.migrate import upgrade
from teimerr.observability.error_tracking import init_error_tracking
from teimerr.observability.logs import configure_logging
from teimerr.settings import Settings
from teimerr.web.app import create_app

# Settings are invalid or missing: the same exit code argparse uses for bad usage.
EXIT_BAD_SETTINGS = 2


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="teimerr", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("web", help="serve the API")
    web.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 inside a container")
    web.add_argument("--port", type=int, default=8000)
    commands.add_parser("migrate", help="bring the database schema up to date")
    args = parser.parse_args(argv)

    settings = _load_settings()
    configure_logging(settings.log_level, settings.log_format)
    init_error_tracking(settings)
    if args.command == "migrate":
        upgrade(settings.sqlalchemy_url)
        return
    uvicorn.run(
        create_app(settings),
        host=args.host,
        port=args.port,
        log_config=None,  # configure_logging owns logging
        access_log=False,  # RequestContextMiddleware writes the access log
        server_header=False,
    )


def _load_settings() -> Settings:
    try:
        return Settings.from_env()
    except ValidationError as error:
        lines = [f"  {'.'.join(map(str, e['loc'])).upper()}: {e['msg']}" for e in error.errors()]
        sys.stderr.write("Invalid settings in the environment:\n" + "\n".join(lines) + "\n")
        sys.stderr.write("docs/configuration.md lists every setting.\n")
        raise SystemExit(EXIT_BAD_SETTINGS) from None
