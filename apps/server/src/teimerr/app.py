from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Any, override

from fastapi import FastAPI

from teimerr.api import health, server_info, v1
from teimerr.db import create_db_engine
from teimerr.errors import PROBLEM_RESPONSES, install_error_handlers, use_problem_media_type
from teimerr.request_context import RequestContextMiddleware
from teimerr.settings import Settings


class _TeimerrApi(FastAPI):
    @override
    def openapi(self) -> dict[str, Any]:
        if self.openapi_schema is None:
            use_problem_media_type(super().openapi())
        return super().openapi()


def create_app(settings: Settings) -> FastAPI:
    """Build the web app. Process setup (logging, error tracking) is the caller's job."""
    engine = create_db_engine(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        yield
        await engine.dispose()

    app = _TeimerrApi(
        title="Teimerr",
        version=version("teimerr-server"),
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
        responses=PROBLEM_RESPONSES,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    install_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(health.router)
    app.include_router(server_info.router)
    app.include_router(v1.router)
    return app
