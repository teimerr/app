import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any, override

import httpx2
import structlog
from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError

from teimerr import SERVER_VERSION
from teimerr.db.database import Database, create_db_engine
from teimerr.services import setup
from teimerr.services.keys import InstanceKeys
from teimerr.settings import Settings
from teimerr.web.auth import install_rate_limit_handler
from teimerr.web.errors import PROBLEM_RESPONSES, install_error_handlers, use_problem_media_type
from teimerr.web.flow import FlowCookieMiddleware
from teimerr.web.oauth.providers import LoginProviders
from teimerr.web.oauth.server import TeimerrAuthorizationServer
from teimerr.web.request_context import RequestContextMiddleware
from teimerr.web.routes import health, invite, oauth, server_info, v1
from teimerr.web.routes import setup as setup_routes

_STARTUP_DATABASE_TIMEOUT_SECONDS = 5

log = structlog.stdlib.get_logger(__name__)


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


def create_app(
    settings: Settings | None = None, *, provider_transport: httpx2.AsyncBaseTransport | None = None
) -> FastAPI:
    """Build the web app. Process setup (logging, error tracking) is the caller's job.

    Without settings, the app reads them from the environment when it starts.
    Building the app touches neither the environment nor the database, so the
    OpenAPI spec can be generated anywhere. `provider_transport` replaces the
    network for calls to login providers; tests pass a fake provider.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        resolved = settings if settings is not None else Settings.from_env()
        database = Database(create_db_engine(resolved))
        keys = InstanceKeys.from_settings(resolved)
        app.state.settings = resolved
        app.state.database = database
        app.state.keys = keys
        app.state.oauth_server = TeimerrAuthorizationServer(resolved.base_url, keys)
        app.state.login_providers = LoginProviders(resolved.base_url, provider_transport)
        await _log_first_start_code(database, resolved)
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
    install_rate_limit_handler(app)
    app.add_middleware(FlowCookieMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(health.router)
    app.include_router(server_info.router)
    app.include_router(v1.router)
    app.include_router(oauth.router)
    app.include_router(setup_routes.router)
    app.include_router(invite.router)
    return app


async def _log_first_start_code(database: Database, settings: Settings) -> None:
    """While the instance has no users, write a setup code to the log (decision 0015).

    The one secret the server logs on purpose: whoever can read the log runs
    the server anyway. The code works once and only until the first user exists.
    """
    try:
        async with (
            asyncio.timeout(_STARTUP_DATABASE_TIMEOUT_SECONDS),
            database.system_session() as db,
        ):
            issued = await setup.first_start_code(db)
    except (TimeoutError, OSError, SQLAlchemyError) as error:
        log.warning(
            "setup_code_not_issued",
            error=type(error).__name__,
            hint="once the database is up and migrated, run `teimerr setup-code`",
        )
        return
    if issued is not None:
        log.warning(
            "setup_code",
            hint="This server has no users yet. Open the URL and enter the code to set it up.",
            url=f"{settings.base_url}/setup",
            code=issued.code,
            expires_at=issued.expires_at.isoformat(),
        )
