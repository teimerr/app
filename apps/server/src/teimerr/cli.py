"""The `teimerr` command. `teimerr web` serves the API; worker and migrate follow."""

import argparse
import sys

import uvicorn
from pydantic import ValidationError

from teimerr.app import create_app
from teimerr.error_tracking import init_error_tracking
from teimerr.logs import configure_logging
from teimerr.settings import Settings

# Settings are invalid or missing: the same exit code argparse uses for bad usage.
EXIT_BAD_SETTINGS = 2


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="teimerr", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("web", help="serve the API")
    web.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 inside a container")
    web.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    settings = _load_settings()
    configure_logging(settings.log_level, settings.log_format)
    init_error_tracking(settings)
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
