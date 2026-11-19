"""What this server is and supports. The app reads it before anything else.

It sits outside /api/v1 so that an app can read it from any server, including
one that speaks a different API version.
"""

import asyncio

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from teimerr import SERVER_VERSION
from teimerr.db.models import LoginKind
from teimerr.services import login_providers
from teimerr.settings import SignupMode
from teimerr.web.deps import DatabaseDep, SettingsDep
from teimerr.web.errors import ApiError

API_VERSIONS = ["v1"]
# Raise when this server stops working with older apps. While the API only
# grows, every app version works.
MIN_APP_VERSION = "0.0.0"
_DATABASE_TIMEOUT_SECONDS = 3

router = APIRouter(tags=["server"])


class AppErrorReporting(BaseModel):
    """Where the app sends crash reports: the operator of this server (decision 0016)."""

    sentry_dsn: str
    environment: str


class ServerInfo(BaseModel):
    version: str = Field(description="The server's release")
    api_versions: list[str] = Field(description="API versions this server serves, e.g. v1")
    features: list[str] = Field(
        description="Optional features this server offers. Apps ignore names they don't know."
    )
    min_app_version: str = Field(description="Older apps must update before using this server")
    app_error_reporting: AppErrorReporting | None = Field(
        description="Null: the app sends no crash reports while connected to this server"
    )
    login_methods: list[LoginKind] = Field(
        description="How people sign in here, e.g. google. Empty until an admin finishes /setup."
    )
    signup_mode: SignupMode = Field(
        description="invite: new people need an invite link. open: anyone can sign up."
    )


@router.get("/api/server-info")
async def server_info(settings: SettingsDep, database: DatabaseDep) -> ServerInfo:
    try:
        async with asyncio.timeout(_DATABASE_TIMEOUT_SECONDS), database.system_session() as db:
            methods = await login_providers.configured_kinds(db)
    except (TimeoutError, OSError, SQLAlchemyError) as error:
        raise ApiError(503, "The database is unreachable.") from error
    reporting = (
        AppErrorReporting(
            sentry_dsn=settings.app_sentry_dsn, environment=settings.sentry_environment
        )
        if settings.app_sentry_dsn is not None
        else None
    )
    return ServerInfo(
        version=SERVER_VERSION,
        api_versions=API_VERSIONS,
        features=[],
        min_app_version=MIN_APP_VERSION,
        app_error_reporting=reporting,
        login_methods=methods,
        signup_mode=settings.signup_mode,
    )
