"""Which part of the server may import which (decision 0018).

The package is split by what code talks to: `db` to Postgres, `web` to HTTP
clients, `observability` to logs and error trackers, `jobs` to the job queue.
A part imports only the parts listed for it in MAY_IMPORT, so the database
layer never reaches into HTTP, and code the worker shares with the API never
needs the web app.
"""

import ast
from collections.abc import Iterator
from importlib.util import resolve_name
from pathlib import Path

import teimerr

SOURCE = Path(teimerr.__file__).parent

# The version and the instance settings, which every part may read.
BASE = {"teimerr", "teimerr.settings"}

# Each top-level module or package of `teimerr`, and the parts it may import
# besides itself. A new part needs an entry before its first import.
MAY_IMPORT: dict[str, set[str]] = {
    "teimerr": set(),
    "teimerr.settings": set(),
    "teimerr.observability": BASE,
    "teimerr.db": BASE,
    # The queue sits below the services, which define user jobs and queue them.
    "teimerr.jobs": BASE | {"teimerr.observability", "teimerr.db"},
    "teimerr.services": BASE | {"teimerr.observability", "teimerr.db", "teimerr.jobs"},
    "teimerr.web": BASE | {"teimerr.observability", "teimerr.db", "teimerr.services"},
    "teimerr.worker": BASE
    | {"teimerr.observability", "teimerr.db", "teimerr.jobs", "teimerr.services"},
    "teimerr.cli": BASE
    | {"teimerr.observability", "teimerr.db", "teimerr.services", "teimerr.web", "teimerr.worker"},
    "teimerr.__main__": {"teimerr.cli"},
}

# Only the web app speaks HTTP. Everything else takes and returns plain values
# and raises its own exceptions, which `teimerr.web` turns into responses.
WEB_FRAMEWORKS = {"fastapi", "starlette"}

# authlib's types are partial and its server core is synchronous; one package
# adapts it, so the rest of the server never sees either (decision 0019).
AUTHLIB_ADAPTER = "teimerr.web.oauth"
# Procrastinate's types are partial too, and a job defined straight on it would
# skip the user scope and the system-job rules of teimerr.jobs (decision 0023).
PROCRASTINATE_ADAPTER = "teimerr.jobs"


def _module_name(path: Path) -> str:
    parts = path.relative_to(SOURCE.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _part(module: str) -> str:
    return ".".join(module.split(".")[:2])


_MODULES = {path: _module_name(path) for path in sorted(SOURCE.rglob("*.py"))}


def _imports(path: Path) -> Iterator[tuple[int, str]]:
    """Each module the file imports, with its line number."""
    module = _MODULES[path]
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                # `from teimerr import db` imports the module teimerr.db.
                submodule = f"{base}.{alias.name}"
                yield node.lineno, submodule if submodule in _MODULES.values() else base


def _location(path: Path, line: int) -> str:
    return f"{path.relative_to(SOURCE.parent)}:{line}"


def test_every_part_of_the_package_has_a_place() -> None:
    parts = {_part(module) for module in _MODULES.values()}

    assert parts - MAY_IMPORT.keys() == set(), (
        f"Add {sorted(parts - MAY_IMPORT.keys())} to MAY_IMPORT in test_layering.py, "
        "with the parts it may import (decision 0018)."
    )
    assert MAY_IMPORT.keys() - parts == set(), (
        f"{sorted(MAY_IMPORT.keys() - parts)} no longer exist; remove them from MAY_IMPORT."
    )


def test_each_part_imports_only_the_parts_below_it() -> None:
    offenders = [
        f"{_location(path, line)}: {_part(module)} imports {imported}"
        for path, module in _MODULES.items()
        for line, imported in _imports(path)
        if imported.split(".")[0] == "teimerr"
        and _part(imported) not in {_part(module), *MAY_IMPORT.get(_part(module), set())}
    ]

    assert offenders == [], (
        "These imports break the layering in MAY_IMPORT. Move what both sides need "
        "into a part they may both import, instead of importing upwards:\n" + "\n".join(offenders)
    )


def test_only_the_web_app_imports_http_frameworks() -> None:
    offenders = [
        f"{_location(path, line)}: {imported}"
        for path, module in _MODULES.items()
        if _part(module) != "teimerr.web"
        for line, imported in _imports(path)
        if imported.split(".")[0] in WEB_FRAMEWORKS
    ]

    assert offenders == [], (
        "Only teimerr.web imports FastAPI or Starlette. Return plain values and raise "
        "your own exceptions, and let teimerr.web turn them into responses:\n"
        + "\n".join(offenders)
    )


def test_only_the_oauth_package_imports_authlib() -> None:
    offenders = [
        f"{_location(path, line)}: {imported}"
        for path, module in _MODULES.items()
        if module != AUTHLIB_ADAPTER and not module.startswith(f"{AUTHLIB_ADAPTER}.")
        for line, imported in _imports(path)
        if imported.split(".")[0] == "authlib"
    ]

    assert offenders == [], (
        f"Only {AUTHLIB_ADAPTER} imports authlib. Add what you need to its server or "
        "providers module and call that instead:\n" + "\n".join(offenders)
    )


def test_only_the_jobs_module_imports_procrastinate() -> None:
    offenders = [
        f"{_location(path, line)}: {imported}"
        for path, module in _MODULES.items()
        if module != PROCRASTINATE_ADAPTER
        for line, imported in _imports(path)
        if imported.split(".")[0] == "procrastinate"
    ]

    assert offenders == [], (
        f"Only {PROCRASTINATE_ADAPTER} imports Procrastinate. Define jobs with its "
        "user_job or system_job, and add what else you need there:\n" + "\n".join(offenders)
    )
