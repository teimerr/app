"""Write the server's OpenAPI spec, the source for packages/api-client.

Run from the repo root: `pnpm api:generate` (which calls this module).
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import PostgresDsn

from teimerr.app import create_app
from teimerr.settings import Settings


def render_spec() -> str:
    # The spec doesn't depend on settings, but building the app needs them.
    # Nothing connects to this database.
    settings = Settings(database_url=PostgresDsn("postgresql://openapi@localhost/openapi"))
    spec: dict[str, Any] = create_app(settings).openapi()
    return json.dumps(spec, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="file to write; stdout if omitted")
    args = parser.parse_args(argv)
    output: Path | None = args.output
    spec = render_spec()
    if output is None:
        sys.stdout.write(spec)
    else:
        output.write_text(spec, encoding="utf-8")


if __name__ == "__main__":
    main()
