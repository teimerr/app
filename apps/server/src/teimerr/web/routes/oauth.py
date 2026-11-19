"""The OAuth endpoints Teimerr's apps sign in through (decision 0019).

1. The app opens `/oauth/authorize` in the browser, with PKCE and the login
   method the person chose in the app (`login_method`, one that server-info
   lists). The server checks the request and redirects to that provider.
2. The provider sends the person back to `/oauth/callback/{kind}`. The server
   signs them in, or up if the sign-up mode or an invite allows it, and
   redirects to the app with a one-time code or an OAuth error.
3. The app swaps the code at `/oauth/token`, refreshes there, and signs out at
   `/oauth/revoke`.

The person sees no server page on the way, only redirects. The one exception
is an error page, for a request the server can't send back to the app
(decision 0022).

These sit outside /api/v1 and the OpenAPI spec: RFC 6749 and 7009 fix their
shape, and their errors are OAuth errors, not problem objects. The web app
never sees its refresh token: the server keeps it in an httpOnly cookie that
only /oauth/token receives.
"""

from urllib.parse import urlencode

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from teimerr.db.models import LoginKind
from teimerr.services import accounts, login_providers, rate_limits
from teimerr.services.accounts import SignInRefusedError
from teimerr.services.keys import UnreadableCredentialError
from teimerr.services.login_providers import ProviderConfig
from teimerr.services.sessions import SESSION_IDLE
from teimerr.web import pages
from teimerr.web.auth import rate_limited
from teimerr.web.deps import (
    DatabaseDep,
    KeysDep,
    LoginProvidersDep,
    OAuthServerDep,
    SettingsDep,
)
from teimerr.web.flow import AUTHORIZE
from teimerr.web.oauth.clients import WEB_CLIENT_ID
from teimerr.web.oauth.providers import ProviderError
from teimerr.web.oauth.server import HttpCall, Invalid, OAuthResponse, Redirect

REFRESH_COOKIE = "teimerr_refresh"
REFRESH_COOKIE_PATH = "/oauth/token"
LOGIN_KINDS: frozenset[LoginKind] = frozenset({"google", "oidc"})
# The authorization request parameter that names the provider (a Teimerr extension).
LOGIN_METHOD = "login_method"

router = APIRouter(include_in_schema=False)
log = structlog.stdlib.get_logger(__name__)


def http_call(request: Request, base_url: str, form: tuple[tuple[str, str], ...] = ()) -> HttpCall:
    query = request.url.query
    return HttpCall(
        method=request.method,
        uri=f"{base_url}{request.url.path}{'?' + query if query else ''}",
        query=tuple(request.query_params.multi_items()),
        form=form,
        headers=dict(request.headers),
    )


async def read_form(request: Request) -> tuple[tuple[str, str], ...]:
    async with request.form() as form:
        return tuple((name, value) for name, value in form.multi_items() if isinstance(value, str))


def _stored_authorization(base_url: str, query: list[list[str]]) -> HttpCall:
    pairs = tuple((name, value) for name, value in query)
    return HttpCall(method="GET", uri=f"{base_url}/oauth/authorize?{urlencode(pairs)}", query=pairs)


async def provider_config(database: DatabaseDep, keys: KeysDep, kind: str) -> ProviderConfig | None:
    """The instance's provider of this kind, if it has one that works."""
    if kind not in LOGIN_KINDS:
        return None
    async with database.system_session() as db:
        try:
            return await login_providers.load(db, keys, kind)
        except UnreadableCredentialError:
            log.error("login_provider_unreadable", kind=kind, hint="run `teimerr setup-code`")
            return None


def _back_to_app(location: str) -> Response:
    return RedirectResponse(location, status_code=302)


@router.get("/oauth/authorize", dependencies=[rate_limited(rate_limits.LOGIN, answer="page")])
async def authorize(
    request: Request,
    database: DatabaseDep,
    settings: SettingsDep,
    keys: KeysDep,
    server: OAuthServerDep,
    providers: LoginProvidersDep,
) -> Response:
    call = http_call(request, settings.base_url)
    match await server.check_authorization(database, call):
        case Redirect(location):
            return _back_to_app(location)
        case Invalid(description):
            return pages.error_page("This sign-in link doesn't work", description, status=400)
        case _:
            pass
    config = await provider_config(database, keys, request.query_params.get(LOGIN_METHOD, ""))
    if config is None:
        description = "Name a login_method that this server's server-info lists."
        return _back_to_app(await server.refuse(database, call, "invalid_request", description))
    request.session.clear()
    request.session[AUTHORIZE] = [[name, value] for name, value in call.query]
    try:
        return await providers.start(request, config)
    except ProviderError as error:
        location = await server.refuse(database, call, "temporarily_unavailable", str(error))
        return _back_to_app(location)


@router.get("/oauth/callback/{kind}", dependencies=[rate_limited(rate_limits.LOGIN, answer="page")])
async def callback(
    kind: str,
    request: Request,
    database: DatabaseDep,
    settings: SettingsDep,
    keys: KeysDep,
    server: OAuthServerDep,
    providers: LoginProvidersDep,
) -> Response:
    query = request.session.get(AUTHORIZE)
    if not isinstance(query, list):
        return pages.start_again()
    call = _stored_authorization(settings.base_url, query)  # pyright: ignore[reportUnknownArgumentType]
    config = await provider_config(database, keys, kind)
    if dict(call.query).get(LOGIN_METHOD) != kind or config is None:
        return pages.start_again()
    try:
        identity = await providers.finish(request, config)
        async with database.system_session() as db:
            user_id = await accounts.sign_in(
                db,
                identity,
                signup_mode=settings.signup_mode,
                invite_code=dict(call.query).get("invite"),
            )
    except ProviderError as error:
        location = await server.refuse(database, call, "access_denied", str(error))
    except SignInRefusedError as refused:
        log.info("sign_in_refused", reason=refused.refusal.name)
        location = await server.refuse(database, call, "access_denied", refused.refusal.value)
    else:
        location = await server.authorize(database, call, user_id)
    request.session.clear()
    return _back_to_app(location)


@router.post("/oauth/token", dependencies=[rate_limited(rate_limits.TOKEN, answer="oauth")])
async def token(
    request: Request, database: DatabaseDep, settings: SettingsDep, server: OAuthServerDep
) -> Response:
    form = await read_form(request)
    fields = dict(form)
    web = fields.get("client_id") == WEB_CLIENT_ID
    refreshing = fields.get("grant_type") == "refresh_token"
    cookie = request.cookies.get(REFRESH_COOKIE)
    if web and refreshing and cookie and "refresh_token" not in fields:
        form = (*form, ("refresh_token", cookie))
    result = await server.token_response(database, http_call(request, settings.base_url, form))

    refresh_token = None
    if web and result.status == 200 and isinstance(result.body, dict):
        refresh_token = result.body.pop("refresh_token", None)
    response = send(result)
    if refresh_token is not None:
        response.set_cookie(
            REFRESH_COOKIE,
            refresh_token,
            max_age=int(SESSION_IDLE.total_seconds()),
            path=REFRESH_COOKIE_PATH,
            secure=settings.https,
            httponly=True,
            samesite="strict",
        )
    # A refused refresh leaves the cookie alone: it may be the loser of a race
    # between two tabs, whose winner has just set the new token.
    return response


@router.post("/oauth/revoke", dependencies=[rate_limited(rate_limits.TOKEN, answer="oauth")])
async def revoke(
    request: Request, database: DatabaseDep, settings: SettingsDep, server: OAuthServerDep
) -> Response:
    form = await read_form(request)
    result = await server.revocation_response(database, http_call(request, settings.base_url, form))
    response = send(result)
    if dict(form).get("client_id") == WEB_CLIENT_ID:
        _forget_refresh_token(response, settings.https)
    return response


def send(result: OAuthResponse) -> Response:
    headers = dict(result.headers)
    if isinstance(result.body, dict):
        return JSONResponse(result.body, status_code=result.status, headers=headers)
    return Response(result.body, status_code=result.status, headers=headers)


def _forget_refresh_token(response: Response, https: bool) -> None:
    response.delete_cookie(
        REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, secure=https, httponly=True, samesite="strict"
    )
