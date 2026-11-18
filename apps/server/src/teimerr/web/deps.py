"""Dependencies for route handlers: what the app's lifespan puts on `app.state`."""

from typing import Annotated

from fastapi import Depends, Request

from teimerr.db.database import Database
from teimerr.settings import Settings


def get_settings(request: Request) -> Settings:
    settings = request.app.state.settings
    if not isinstance(settings, Settings):
        raise TypeError("The app's lifespan sets app.state.settings; is the app started?")
    return settings


def get_database(request: Request) -> Database:
    database = request.app.state.database
    if not isinstance(database, Database):
        raise TypeError("The app's lifespan sets app.state.database; is the app started?")
    return database


SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
