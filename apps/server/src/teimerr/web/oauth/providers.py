"""Signing in at a login provider, with authlib's Starlette client.

authlib does the OpenID Connect work: discovery, `state`, `nonce`, PKCE, the
code exchange and the ID token checks (signature against the provider's keys,
issuer, audience, expiry, nonce). Every provider kind goes through it. Clients
are built from the provider's settings, not registered at startup, because an
admin can change them while the server runs. Each process keeps a client per
settings for an hour, so the provider's discovery document and keys are fetched
once rather than on every sign-in; changed settings get a new client.

authlib keeps the flow's state in `request.session`, which is the signed flow
cookie (`teimerr.web.flow`).
"""

# authlib ships no types. Pyright uses typeshed's stubs, written for authlib 1.6,
# which leave many parameters unknown and differ from 1.9 in places (handlers
# returning None, response shapes). This package is where authlib's types end:
# everything it hands to the rest of the server is typed.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false

import time
from typing import Any, cast

import httpx2
import structlog
from authlib.integrations.starlette_client import (
    OAuthError,
    StarletteIntegration,
    StarletteOAuth2App,
)
from joserfc.errors import JoseError
from starlette.requests import Request
from starlette.responses import Response

from teimerr.db.models import LoginKind
from teimerr.services.accounts import Identity
from teimerr.services.login_providers import GOOGLE_ISSUER, ProviderConfig

# Google's ID tokens name their issuer either way.
_GOOGLE_ISSUERS = [GOOGLE_ISSUER, "accounts.google.com"]
_SCOPE = "openid email profile"
_TIMEOUT_SECONDS = 10
# How long a client, and the provider metadata it fetched, is reused.
_CLIENT_SECONDS = 3600
# Old clients (replaced settings, failed setup tests) are dropped beyond this.
_MAX_CLIENTS = 8

log = structlog.stdlib.get_logger(__name__)


class ProviderError(Exception):
    """The sign-in at the provider failed or was cancelled. The message names no data."""


class LoginProviders:
    def __init__(self, base_url: str, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        """`transport` replaces the network for calls to providers; tests pass a fake provider."""
        self._base_url = base_url
        self._transport = transport
        self._clients: dict[ProviderConfig, tuple[float, StarletteOAuth2App]] = {}

    def redirect_uri(self, kind: LoginKind) -> str:
        """Where the provider sends the person back; the admin registers it with the provider."""
        return f"{self._base_url}/oauth/callback/{kind}"

    async def start(
        self, request: Request, config: ProviderConfig, *, state: str | None
    ) -> Response:
        """Send the person to the provider."""
        params = {"prompt": "select_account"} if config.kind == "google" else {}
        try:
            response: Response = await self._client(config).authorize_redirect(
                request, self.redirect_uri(config.kind), state=state, **params
            )
        except (httpx2.HTTPError, ValueError, KeyError) as error:
            # Discovery failed: the provider is down, or the issuer is wrong.
            log.warning("login_provider_unreachable", kind=config.kind, error=type(error).__name__)
            raise ProviderError("The login provider can't be reached.") from None
        return response

    async def finish(self, request: Request, config: ProviderConfig) -> Identity:
        """The identity from the provider's verified ID token, on the way back."""
        options = {"iss": {"essential": True, "values": _GOOGLE_ISSUERS}}
        try:
            token: dict[str, Any] = await self._client(config).authorize_access_token(
                request, claims_options=options if config.kind == "google" else None
            )
        except (OAuthError, JoseError, httpx2.HTTPError, ValueError, KeyError) as error:
            # Only the type: OAuth errors can quote the provider's response.
            log.warning("login_provider_failed", kind=config.kind, error=type(error).__name__)
            raise ProviderError("The sign-in at the login provider didn't complete.") from None
        claims = token.get("userinfo")
        if not isinstance(claims, dict) or not claims.get("sub"):
            log.warning("login_provider_sent_no_id_token", kind=config.kind)
            raise ProviderError("The login provider didn't confirm who signed in.")
        return _identity(config, cast(dict[str, Any], claims))

    def _client(self, config: ProviderConfig) -> StarletteOAuth2App:
        now = time.monotonic()
        cached = self._clients.get(config)
        if cached is not None and now - cached[0] < _CLIENT_SECONDS:
            return cached[1]
        client = self._new_client(config)
        if len(self._clients) >= _MAX_CLIENTS:
            oldest = min(self._clients, key=lambda key: self._clients[key][0])
            del self._clients[oldest]
        self._clients[config] = (now, client)
        return client

    def _new_client(self, config: ProviderConfig) -> StarletteOAuth2App:
        client_kwargs: dict[str, Any] = {
            "scope": _SCOPE,
            "code_challenge_method": "S256",
            "timeout": _TIMEOUT_SECONDS,
        }
        if self._transport is not None:
            client_kwargs["transport"] = self._transport
        return StarletteOAuth2App(
            StarletteIntegration(config.kind),
            name=config.kind,
            client_id=config.client_id,
            client_secret=config.client_secret,
            server_metadata_url=config.metadata_url,
            client_kwargs=client_kwargs,
        )


def _identity(config: ProviderConfig, claims: dict[str, Any]) -> Identity:
    email = claims.get("email")
    name = claims.get("name")
    return Identity(
        provider=config.kind,
        # One spelling for Google, since identities are unique per issuer.
        issuer=GOOGLE_ISSUER if config.kind == "google" else str(claims["iss"]),
        subject=str(claims["sub"]),
        email=email if isinstance(email, str) and email else None,
        email_verified=claims.get("email_verified") is True,
        name=name if isinstance(name, str) and name else None,
    )
