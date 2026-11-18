"""Dependencies for route handlers: what `create_app` puts on `app.state`."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from teimerr.settings import Settings


def get_settings(request: Request) -> Settings:
    settings = request.app.state.settings
    if not isinstance(settings, Settings):
        raise TypeError("create_app puts the Settings on app.state.settings")
    return settings


def get_engine(request: Request) -> AsyncEngine:
    engine = request.app.state.engine
    if not isinstance(engine, AsyncEngine):
        raise TypeError("create_app puts the database engine on app.state.engine")
    return engine


SettingsDep = Annotated[Settings, Depends(get_settings)]
EngineDep = Annotated[AsyncEngine, Depends(get_engine)]
