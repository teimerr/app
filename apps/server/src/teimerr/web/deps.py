"""Dependencies for route handlers: what the app's lifespan puts on `app.state`."""

from typing import Annotated

from fastapi import Depends, Request

from teimerr.db.database import Database
from teimerr.services.keys import InstanceKeys
from teimerr.settings import Settings
from teimerr.web.live import LiveHub
from teimerr.web.oauth.providers import LoginProviders
from teimerr.web.oauth.server import TeimerrAuthorizationServer


def _state[T](request: Request, name: str, kind: type[T]) -> T:
    value = getattr(request.app.state, name, None)
    if not isinstance(value, kind):
        raise TypeError(f"The app's lifespan sets app.state.{name}; is the app started?")
    return value


def get_settings(request: Request) -> Settings:
    return _state(request, "settings", Settings)


def get_database(request: Request) -> Database:
    return _state(request, "database", Database)


def get_keys(request: Request) -> InstanceKeys:
    return _state(request, "keys", InstanceKeys)


def get_oauth_server(request: Request) -> TeimerrAuthorizationServer:
    return _state(request, "oauth_server", TeimerrAuthorizationServer)


def get_login_providers(request: Request) -> LoginProviders:
    return _state(request, "login_providers", LoginProviders)


def get_live_hub(request: Request) -> LiveHub:
    return _state(request, "live_hub", LiveHub)


SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
KeysDep = Annotated[InstanceKeys, Depends(get_keys)]
OAuthServerDep = Annotated[TeimerrAuthorizationServer, Depends(get_oauth_server)]
LoginProvidersDep = Annotated[LoginProviders, Depends(get_login_providers)]
LiveHubDep = Annotated[LiveHub, Depends(get_live_hub)]
