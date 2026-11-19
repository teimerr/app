"""The server declares every package it imports as a runtime dependency.

A package that comes only with the dev tools, or only through another
dependency, works in tests and breaks in the image, or on the day that other
dependency drops it. httpx2 was a dev dependency while `teimerr.web` imported it.
"""

import ast
import re
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

import teimerr

SOURCE = Path(teimerr.__file__).parent
PYPROJECT = SOURCE.parents[1] / "pyproject.toml"


def _normalized(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _imported() -> dict[str, str]:
    """Each top-level package the server imports, with one file that imports it."""
    found: dict[str, str] = {}
    for path in sorted(SOURCE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top not in sys.stdlib_module_names and top != "teimerr":
                    found.setdefault(top, f"{path.relative_to(SOURCE.parent)}:{node.lineno}")
    return found


def test_every_imported_package_is_a_declared_runtime_dependency() -> None:
    project = tomllib.loads(PYPROJECT.read_text())["project"]
    declared = {
        _normalized(re.split(r"[\[<>=!~;\s]", requirement, maxsplit=1)[0])
        for requirement in project["dependencies"]
    }
    distributions = packages_distributions()

    missing = [
        f"{where}: {module} (from {', '.join(distributions.get(module, ['?']))})"
        for module, where in _imported().items()
        if not {_normalized(d) for d in distributions.get(module, [module])} & declared
    ]

    assert missing == [], (
        "Add these to [project].dependencies in apps/server/pyproject.toml with "
        "`uv add --package teimerr-server <name>`; the server imports them:\n" + "\n".join(missing)
    )
