"""Write the server's OpenAPI spec, the source for packages/api-client.

Run from the repo root: `pnpm api:generate` (which calls this module).
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from teimerr.web.app import create_app


def render_spec() -> str:
    # The app isn't started, so no settings or database are needed.
    spec: dict[str, Any] = create_app().openapi()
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
