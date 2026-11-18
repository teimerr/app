from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any, override

from fastapi import FastAPI

from teimerr import SERVER_VERSION
from teimerr.db.database import Database, create_db_engine
from teimerr.settings import Settings
from teimerr.web.errors import PROBLEM_RESPONSES, install_error_handlers, use_problem_media_type
from teimerr.web.request_context import RequestContextMiddleware
from teimerr.web.routes import health, server_info, v1


class _TeimerrApi(FastAPI):
    @override
    def openapi(self) -> dict[str, Any]:
        if self.openapi_schema is None:
            spec = super().openapi()
            # FastAPI caches the raw spec; cache only a fully converted one.
            self.openapi_schema = None
            use_problem_media_type(spec)
            self.openapi_schema = spec
        return self.openapi_schema


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the web app. Process setup (logging, error tracking) is the caller's job.

    Without settings, the app reads them from the environment when it starts.
    Building the app touches neither the environment nor the database, so the
    OpenAPI spec can be generated anywhere.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        resolved = settings if settings is not None else Settings.from_env()
        database = Database(create_db_engine(resolved))
        app.state.settings = resolved
        app.state.database = database
        try:
            yield
        finally:
            await database.dispose()

    app = _TeimerrApi(
        title="Teimerr",
        version=SERVER_VERSION,
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
        responses=PROBLEM_RESPONSES,
        lifespan=lifespan,
    )
    install_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(health.router)
    app.include_router(server_info.router)
    app.include_router(v1.router)
    return app
