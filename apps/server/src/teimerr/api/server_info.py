"""What this server is and supports. The app reads it before anything else.

It sits outside /api/v1 so that an app can read it from any server, including
one that speaks a different API version.
"""

from importlib.metadata import version

from fastapi import APIRouter
from pydantic import BaseModel, Field

from teimerr.api.deps import SettingsDep

API_VERSIONS = ["v1"]
# Raise when this server stops working with older apps. While the API only
# grows, every app version works.
MIN_APP_VERSION = "0.0.0"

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


@router.get("/api/server-info")
async def server_info(settings: SettingsDep) -> ServerInfo:
    reporting = (
        AppErrorReporting(
            sentry_dsn=settings.app_sentry_dsn, environment=settings.sentry_environment
        )
        if settings.app_sentry_dsn is not None
        else None
    )
    return ServerInfo(
        version=version("teimerr-server"),
        api_versions=API_VERSIONS,
        features=[],
        min_app_version=MIN_APP_VERSION,
        app_error_reporting=reporting,
    )
