"""Structural rules for the HTTP API, checked on the generated OpenAPI spec."""

from typing import Any

import pytest
from fastapi import FastAPI

from support import error_routes
from teimerr.web.errors import PROBLEM_MEDIA_TYPE

# CLAUDE.md, "Multi-user rules": everything else lives under /api/v1.
UNVERSIONED_PATHS = {"/healthz", "/readyz", "/api/server-info"}


def _operations(spec: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (path, method, operation)
        for path, path_item in spec["paths"].items()
        for method, operation in path_item.items()
    ]


def test_app_endpoints_live_under_api_v1(app: FastAPI) -> None:
    outside = {path for path in app.openapi()["paths"] if not path.startswith("/api/v1/")}

    assert outside <= UNVERSIONED_PATHS, (
        f"{sorted(outside - UNVERSIONED_PATHS)} sit outside /api/v1. Add app-facing "
        "endpoints to teimerr.web.routes.v1.router; old and new apps depend on the version prefix."
    )


def test_every_error_response_is_documented_as_a_problem(app: FastAPI) -> None:
    # Includes a route with a request body (FastAPI would document its own 422
    # for it) and an HTML route (FastAPI files its errors under text/html).
    app.include_router(error_routes)
    spec = app.openapi()

    for path, method, operation in _operations(spec):
        errors = {status for status in operation["responses"] if not status.startswith("2")}
        assert errors == {"default"}, f"{method} {path} documents its own {errors - {'default'}}"
        assert operation["responses"]["default"]["content"] == {
            PROBLEM_MEDIA_TYPE: {"schema": {"$ref": "#/components/schemas/Problem"}}
        }, f"{method} {path}: errors are sent as {PROBLEM_MEDIA_TYPE}"
    assert "HTTPValidationError" not in spec["components"]["schemas"]


def test_a_spec_that_fails_to_convert_is_not_cached(app: FastAPI) -> None:
    errors_as: dict[str, Any] = {"content": {"text/plain": {}, "application/xml": {}}}

    @app.get("/api/v1/two-error-types", responses={"default": errors_as})
    async def two_error_types() -> None:
        return None

    for _ in range(2):
        with pytest.raises(ValueError, match="unpack"):
            app.openapi()
