"""Teimerr's authorization server for its own apps, on authlib's protocol core.

authlib validates the requests and shapes the responses: the authorization
code grant with PKCE (S256 only, required), refresh tokens with a new one on
every use, revocation (RFC 7009) and the `iss` parameter (RFC 9207). This
module supplies what authlib leaves to the framework and the application:

- **A Starlette adapter.** authlib ships server integrations only for Flask
  and Django. Routes read the request in async code into an `HttpCall`, and
  responses come back as `OAuthResponse` for the routes to send.
- **Storage, across an async bridge.** authlib calls its storage hooks
  synchronously; the server allows no sync database access. Each authlib call
  runs in a worker thread inside one `teimerr_system` transaction, and the
  hooks run their queries back on the event loop (`anyio.from_thread.run`).
  So a refresh's lookup, rotation and revocation commit together, and the
  lookup's row lock makes concurrent refreshes take turns.
"""

# authlib ships no types. Pyright uses typeshed's stubs, written for authlib 1.6,
# which leave many parameters unknown and differ from 1.9 in places (handlers
# returning None, response shapes). This package is where authlib's types end:
# everything it hands to the rest of the server is typed.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false

from collections import defaultdict
from collections.abc import Callable, Collection, Coroutine, Mapping
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Literal, cast, override
from uuid import UUID, uuid7

import anyio.from_thread
import anyio.to_thread
from authlib.oauth2.rfc6749 import (
    AuthorizationCodeMixin,
    AuthorizationServer,
    ClientMixin,
    InvalidGrantError,
    InvalidRequestError,
    OAuth2Error,
    OAuth2Payload,
    OAuth2Request,
    TokenMixin,
)
from authlib.oauth2.rfc6749.grants import AuthorizationCodeGrant, RefreshTokenGrant
from authlib.oauth2.rfc7009 import RevocationEndpoint
from authlib.oauth2.rfc7636 import CodeChallenge
from authlib.oauth2.rfc9207 import IssuerParameter
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.database import Database
from teimerr.db.models import Client
from teimerr.services import oauth_codes, sessions, tokens
from teimerr.services.keys import InstanceKeys
from teimerr.services.oauth_codes import AuthorizationCode
from teimerr.services.sessions import RefreshGrant
from teimerr.web.oauth.clients import AppClient, app_clients

# Long enough for any device name a phone reports.
_DEVICE_NAME_LENGTH = 100


@dataclass(frozen=True, slots=True)
class HttpCall:
    """What authlib needs from an HTTP request, read beforehand in async code."""

    method: str
    uri: str
    query: tuple[tuple[str, str], ...] = ()
    form: tuple[tuple[str, str], ...] = ()
    headers: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(slots=True)
class OAuthResponse:
    status: int
    body: dict[str, Any] | str
    headers: list[tuple[str, str]]

    @property
    def location(self) -> str | None:
        return next((value for name, value in self.headers if name.lower() == "location"), None)

    @location.setter
    def location(self, value: str) -> None:
        self.headers = [(n, v) for n, v in self.headers if n.lower() != "location"]
        self.headers.append(("Location", value))


@dataclass(frozen=True, slots=True)
class Valid:
    """An authorization request this server will answer once the user has signed in."""

    client_id: str


@dataclass(frozen=True, slots=True)
class Redirect:
    """An invalid request whose client and redirect URI are known: tell the client."""

    location: str


@dataclass(frozen=True, slots=True)
class Invalid:
    """An invalid request that can't be sent back to a client: show the person a page."""

    description: str


type AuthorizationCheck = Valid | Redirect | Invalid

# RFC 6749 §4.1.2.1: the authorization endpoint's errors that Teimerr sends back.
type RefusalError = Literal["access_denied", "invalid_request", "temporarily_unavailable"]


class _Context:
    """The transaction an authlib call runs in, reachable from its worker thread."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def run[T](self, query: Callable[[AsyncSession], Coroutine[Any, Any, T]]) -> T:
        return anyio.from_thread.run(query, self._db)


class _Payload(OAuth2Payload):
    def __init__(self, pairs: tuple[tuple[str, str], ...]) -> None:
        self._datalist: defaultdict[str, list[str]] = defaultdict(list)
        for name, value in pairs:
            self._datalist[name].append(value)
        self._data = {name: values[0] for name, values in self._datalist.items()}

    @property
    @override
    def data(self) -> dict[str, str]:
        return self._data

    @property
    @override
    def datalist(self) -> defaultdict[str, list[str]]:
        return self._datalist


class _Request(OAuth2Request):
    def __init__(self, call: HttpCall, context: _Context) -> None:
        super().__init__(call.method, call.uri, headers=dict(call.headers))
        self.params = _Payload((*call.query, *call.form))
        self.payload = self.params
        self.context = context
        self._args = _Payload(call.query).data
        self._form = _Payload(call.form).data

    @property
    @override
    def args(self) -> dict[str, str | None]:
        return dict(self._args)

    @property
    @override
    def form(self) -> dict[str, str]:
        return self._form


def _ours(request: OAuth2Request) -> _Request:
    if not isinstance(request, _Request):
        raise TypeError("Pass requests to the server as an HttpCall")
    return request


@dataclass(frozen=True, slots=True)
class _Client(ClientMixin):
    app: AppClient

    def get_client_id(self) -> str:
        return self.app.client_id

    def get_default_redirect_uri(self) -> str:
        # Empty: every authorization request must name its redirect URI.
        return ""

    def get_allowed_scope(self, scope: Collection[str] | str) -> str:  # noqa: ARG002 - no scopes
        return ""

    def check_redirect_uri(self, redirect_uri: str) -> bool:
        return redirect_uri == self.app.redirect_uri

    def check_client_secret(self, client_secret: str) -> bool:  # noqa: ARG002 - public clients
        return False

    def check_endpoint_auth_method(self, method: str, endpoint: str) -> bool:  # noqa: ARG002
        return method == "none"

    def check_response_type(self, response_type: str) -> bool:
        return response_type == "code"

    def check_grant_type(self, grant_type: str) -> bool:
        return grant_type in {"authorization_code", "refresh_token"}


@dataclass(frozen=True, slots=True)
class _Owner:
    """The signed-in user an authorization code is issued to."""

    user_id: UUID


@dataclass(frozen=True, slots=True)
class _TokenUser:
    """Whom tokens are issued to, and the device session they belong to."""

    user_id: UUID
    session_id: UUID


@dataclass(frozen=True, slots=True)
class _Code(AuthorizationCodeMixin):
    code: AuthorizationCode

    @property
    def code_challenge(self) -> str:
        return self.code.code_challenge

    @property
    def code_challenge_method(self) -> str:
        return self.code.code_challenge_method

    def get_redirect_uri(self) -> str:
        return self.code.redirect_uri

    def get_scope(self) -> str:
        return ""


@dataclass(frozen=True, slots=True)
class _SessionToken(TokenMixin):
    """A refresh or access token, as far as authlib needs it: whose client it belongs to."""

    session_id: UUID
    platform: Client
    grant: RefreshGrant | None = None

    def check_client(self, client: ClientMixin) -> bool:
        return isinstance(client, _Client) and client.app.platform == self.platform

    def get_scope(self) -> str:
        return ""

    def get_expires_in(self) -> int:
        return 0

    def is_expired(self) -> bool:
        return False

    def is_revoked(self) -> bool:
        return False


class _S256Required(CodeChallenge):
    SUPPORTED_CODE_CHALLENGE_METHOD = ["S256"]  # noqa: RUF012 - authlib's class attribute
    DEFAULT_CODE_CHALLENGE_METHOD = "S256"

    @override
    def validate_code_challenge(self, grant: Any, redirect_uri: Any) -> None:
        # authlib lets an authorization request without a challenge through and
        # fails it only at the token endpoint; refuse it up front instead.
        data = _ours(grant.request).params.data
        if not data.get("code_challenge") or data.get("code_challenge_method") != "S256":
            raise InvalidRequestError("PKCE with code_challenge_method=S256 is required.")
        super().validate_code_challenge(grant, redirect_uri)


class _CodeGrant(AuthorizationCodeGrant):
    TOKEN_ENDPOINT_AUTH_METHODS = ["none"]  # noqa: RUF012 - authlib's class attribute

    @override
    def save_authorization_code(self, code: str, request: OAuth2Request) -> None:
        ours = _ours(request)
        owner = cast(_Owner, ours.user)
        data = ours.params.data
        ours.context.run(
            partial(
                oauth_codes.save_code,
                code=code,
                user_id=owner.user_id,
                client_id=data["client_id"],
                redirect_uri=data["redirect_uri"],
                code_challenge=data["code_challenge"],
                code_challenge_method=data["code_challenge_method"],
            )
        )

    @override
    def query_authorization_code(self, code: str, client: ClientMixin) -> _Code | None:
        found = _ours(self.request).context.run(
            partial(oauth_codes.find_code, code=code, client_id=client.get_client_id())
        )
        return _Code(found) if found is not None else None

    @override
    def delete_authorization_code(self, authorization_code: _Code) -> None:
        _ours(self.request).context.run(
            partial(oauth_codes.delete_code, code_id=authorization_code.code.id)
        )

    @override
    def authenticate_user(self, authorization_code: _Code) -> _TokenUser:
        # The session doesn't exist yet: save_token creates it under this ID,
        # which the access token already names.
        return _TokenUser(user_id=authorization_code.code.user_id, session_id=uuid7())


class _RefreshGrant(RefreshTokenGrant):
    TOKEN_ENDPOINT_AUTH_METHODS = ["none"]  # noqa: RUF012 - authlib's class attribute
    INCLUDE_NEW_REFRESH_TOKEN = True

    @override
    def authenticate_refresh_token(  # pyright: ignore[reportIncompatibleMethodOverride] - None is "no such token"
        self, refresh_token: str
    ) -> _SessionToken | None:
        grant = _ours(self.request).context.run(
            partial(sessions.use_refresh_token, refresh_token=refresh_token)
        )
        if grant is None:
            return None
        return _SessionToken(session_id=grant.session_id, platform=grant.client, grant=grant)

    @override
    def authenticate_user(self, refresh_token: _SessionToken) -> _TokenUser:
        if refresh_token.grant is None:
            raise TypeError("a refresh grant always carries its RefreshGrant")
        return _TokenUser(user_id=refresh_token.grant.user_id, session_id=refresh_token.session_id)

    @override
    def revoke_old_credential(self, refresh_token: TokenMixin) -> None:
        """Nothing to do: save_token marks the old token used as it stores the new one."""


class _Revocation(RevocationEndpoint):
    CLIENT_AUTH_METHODS = ["none"]  # noqa: RUF012 - authlib's class attribute

    @override
    def authenticate_token(
        self, request: OAuth2Request, client: ClientMixin
    ) -> _SessionToken | None:
        self.check_params(request, client)
        ours = _ours(request)
        server = cast(TeimerrAuthorizationServer, self.server)
        found = server.find_session_token(ours.context, ours.form["token"])
        if found is not None and not found.check_client(client):
            raise InvalidGrantError()
        return found

    @override
    def query_token(self, token_string: str, token_type_hint: str | None) -> None:
        raise NotImplementedError("authenticate_token looks tokens up itself")

    @override
    def revoke_token(self, token: _SessionToken, request: OAuth2Request) -> None:
        _ours(request).context.run(partial(sessions.revoke_session, session_id=token.session_id))


class _Issuer(IssuerParameter):
    def __init__(self, issuer: str) -> None:
        self._issuer = issuer

    @override
    def get_issuer(self) -> str:
        return self._issuer


class TeimerrAuthorizationServer(AuthorizationServer):
    def __init__(self, issuer: str, keys: InstanceKeys) -> None:
        super().__init__()
        self._issuer = issuer
        self._keys = keys
        self._clients = {app.client_id: _Client(app) for app in app_clients(issuer)}
        self._issuer_parameter = _Issuer(issuer)
        # The stub wants authlib's BearerTokenGenerator; any callable of its shape works.
        self.register_token_generator("default", cast(Any, self._generate_token))
        self.register_grant(_CodeGrant, [_S256Required(required=True)])
        self.register_grant(_RefreshGrant)
        self.register_endpoint(_Revocation)
        self.register_extension(self._issuer_parameter)

    # What the routes call. Each runs authlib in a worker thread, in one transaction.

    async def check_authorization(self, database: Database, call: HttpCall) -> AuthorizationCheck:
        def check(request: _Request) -> AuthorizationCheck:
            try:
                self.get_consent_grant(request)
            except OAuth2Error as error:
                if error.redirect_uri:
                    return Redirect(self._redirect(request, error))
                return Invalid(error.description or error.error or "invalid_request")
            return Valid(client_id=request.params.data["client_id"])

        return await self._call(database, call, check)

    async def authorize(self, database: Database, call: HttpCall, user_id: UUID) -> str:
        """Issue a code to the signed-in user; the client's redirect URI with the code."""

        def authorize(request: _Request) -> str:
            grant = self.get_consent_grant(request)
            response = cast(
                OAuthResponse,
                self.create_authorization_response(
                    request, grant_user=_Owner(user_id), grant=grant
                ),
            )
            if response.location is None:
                raise RuntimeError("authorization responses redirect")
            return response.location

        return await self._call(database, call, authorize)

    async def refuse(
        self, database: Database, call: HttpCall, error: RefusalError, description: str
    ) -> str:
        """The client's redirect URI with an error, for a request that was valid itself."""

        def refuse(request: _Request) -> str:
            grant = self.get_consent_grant(request)
            refusal = OAuth2Error(
                error=error,
                description=description,
                redirect_uri=grant.redirect_uri,
                state=request.params.state,
            )
            return self._redirect(request, refusal)

        return await self._call(database, call, refuse)

    async def token_response(self, database: Database, call: HttpCall) -> OAuthResponse:
        return await self._call(
            database, call, lambda request: cast(OAuthResponse, self.create_token_response(request))
        )

    async def revocation_response(self, database: Database, call: HttpCall) -> OAuthResponse:
        return await self._call(
            database,
            call,
            lambda request: cast(
                OAuthResponse, self.create_endpoint_response("revocation", request)
            ),
        )

    async def _call[T](self, database: Database, call: HttpCall, run: Callable[[_Request], T]) -> T:
        async with database.system_session() as db:
            return await anyio.to_thread.run_sync(run, _Request(call, _Context(db)))

    def _redirect(self, request: _Request, error: OAuth2Error) -> str:
        response = cast(OAuthResponse, self.handle_error_response(request, error))
        # RFC 9207: error responses name the issuer too.
        self._issuer_parameter.add_issuer_parameter(self, response)
        if response.location is None:
            raise RuntimeError("an error with a redirect URI redirects")
        return response.location

    def find_session_token(self, context: _Context, token: str) -> _SessionToken | None:
        """The session behind an access token or a refresh token, if it is still active."""
        claims = tokens.verify_access_token(self._keys, self._issuer, token)
        if claims is not None:
            platform = context.run(partial(sessions.session_client, session_id=claims.session_id))
            return None if platform is None else _SessionToken(claims.session_id, platform)
        grant = context.run(partial(sessions.session_of_refresh_token, refresh_token=token))
        return None if grant is None else _SessionToken(grant.session_id, grant.client)

    # authlib's hooks.

    @override
    def query_client(  # pyright: ignore[reportIncompatibleMethodOverride] - None is "no such client"
        self, client_id: str
    ) -> _Client | None:
        return self._clients.get(client_id)

    @override
    def save_token(self, token: dict[str, Any], request: OAuth2Request) -> None:
        ours = _ours(request)
        user = cast(_TokenUser, ours.user)
        if ours.params.grant_type == "authorization_code":
            client = cast(_Client, ours.client)
            device_name = ours.params.data.get("device_name", "").strip()[:_DEVICE_NAME_LENGTH]
            ours.context.run(
                partial(
                    sessions.create_session,
                    session_id=user.session_id,
                    user_id=user.user_id,
                    client=client.app.platform,
                    device_name=device_name or None,
                    refresh_token=token["refresh_token"],
                )
            )
        else:
            credential = cast(_SessionToken, ours.refresh_token)
            if credential.grant is None:
                raise TypeError("a refresh grant always carries its RefreshGrant")
            ours.context.run(
                partial(
                    sessions.rotate_refresh_token,
                    grant=credential.grant,
                    refresh_token=token["refresh_token"],
                )
            )

    def _generate_token(
        self,
        grant_type: str,  # noqa: ARG002 - authlib's signature
        client: ClientMixin,
        user: _TokenUser,
        scope: str | None = None,  # noqa: ARG002
        expires_in: int | None = None,  # noqa: ARG002
        include_refresh_token: bool = True,
    ) -> dict[str, Any]:
        token: dict[str, Any] = {
            "token_type": "Bearer",
            "access_token": tokens.issue_access_token(
                self._keys,
                self._issuer,
                user_id=user.user_id,
                session_id=user.session_id,
                client_id=client.get_client_id(),
            ),
            "expires_in": tokens.ACCESS_TOKEN_SECONDS,
        }
        if include_refresh_token:
            token["refresh_token"] = tokens.new_secret()
        return token

    @override
    def create_oauth2_request(self, request: object) -> OAuth2Request:
        if isinstance(request, _Request):
            return request
        raise TypeError("Pass requests to the server as an HttpCall")

    @override
    def create_json_request(self, request: object) -> Any:
        raise NotImplementedError("Teimerr's endpoints take forms, not JSON")

    @override
    def handle_response(self, status: int, body: object, headers: object) -> OAuthResponse:
        # authlib passes a dict or "" as the body, and a list of pairs as the headers.
        pairs = headers.items() if isinstance(headers, Mapping) else headers
        return OAuthResponse(
            status=status,
            body=cast(dict[str, Any], body) if isinstance(body, dict) else str(body),
            headers=[(str(name), str(value)) for name, value in cast(Any, pairs)],
        )

    @override
    def send_signal(self, name: str, *args: object, **kwargs: object) -> None:
        """authlib's signals; nothing listens."""
