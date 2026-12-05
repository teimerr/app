"""The OAuth endpoints Teimerr's apps sign in through (decision 0019).

1. The app opens `/oauth/authorize` in the browser, with PKCE and the login
   method the person chose in the app (`login_method`, one that server-info
   lists). The server checks the request and redirects to that provider.
2. The provider sends the person back to `/oauth/callback/{kind}`. The server
   signs them in, or up if the sign-up mode or an invite allows it, and
   redirects to the app with a one-time code or an OAuth error.
3. The app swaps the code at `/oauth/token`, refreshes there, and signs out at
   `/oauth/revoke`.

The setup screen signs in the same way, naming its setup code (`setup_code`):
the sign-in goes through the provider being tested (`teimerr.web.routes.v1.setup`)
instead of a saved one. Coming back, the server saves that provider and
settles who is admin (`teimerr.services.setup`), then signs the web app in as
the person who tested it, if they have an account here.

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
from teimerr.services import accounts, login_providers, rate_limits, setup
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
from teimerr.web.flow import AUTHORIZE, is_native_return, native_return_state
from teimerr.web.oauth.clients import NATIVE_REDIRECT_URI, WEB_CLIENT_ID
from teimerr.web.oauth.providers import ProviderError
from teimerr.web.oauth.server import HttpCall, Invalid, OAuthResponse, Redirect, Valid

REFRESH_COOKIE = "teimerr_refresh"
REFRESH_COOKIE_PATH = "/oauth/token"
LOGIN_KINDS: frozenset[LoginKind] = frozenset({"google", "oidc"})
# The authorization request parameter that names the provider (a Teimerr extension).
LOGIN_METHOD = "login_method"
# Names the setup code whose provider the sign-in tests (a Teimerr extension).
SETUP_CODE = "setup_code"

SIGN_IN_EXPIRED = "This sign-in has expired or was started elsewhere. Start again."
SETUP_ONLY_ON_WEB = "Setup runs in the web app."
SETUP_CODE_GONE = (
    "The setup code is wrong, used or expired, or no provider was entered for it. "
    "Start setup again."
)
SETUP_TEST_FAILED = (
    "The test sign-in didn't work, so nothing was saved. "
    "Check the client ID, the secret and the redirect URI."
)
SETUP_SAVED_FOR_SOMEONE_ELSE = (
    "The login provider works and is saved. The account you tested it with "
    "has no access to this server, so you're not signed in."
)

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


def _restart_sign_in(request: Request, settings: SettingsDep, keys: KeysDep) -> Response:
    if is_native_return(keys, request.query_params.get("state")):
        # With no app state or code, the browser sheet returns an error to its caller.
        error = urlencode({"error": "invalid_request", "error_description": SIGN_IN_EXPIRED})
        location = f"{NATIVE_REDIRECT_URI}?{error}"
    elif settings.web_app_dir is not None:
        # The web callback already explains an expired flow when app state is missing.
        location = "/auth"
    else:
        return pages.start_again()
    return RedirectResponse(
        location,
        status_code=302,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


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
        case Valid(client_id):
            pass
    method = request.query_params.get(LOGIN_METHOD, "")
    setup_code = request.query_params.get(SETUP_CODE)
    if setup_code is None:
        config = await provider_config(database, keys, method)
        if config is None:
            description = "Name a login_method that this server's server-info lists."
            return _back_to_app(await server.refuse(database, call, "invalid_request", description))
    else:
        if client_id != WEB_CLIENT_ID:
            return _back_to_app(
                await server.refuse(database, call, "invalid_request", SETUP_ONLY_ON_WEB)
            )
        config = await _provider_under_test(database, keys, setup_code, method)
        if config is None:
            return _back_to_app(
                await server.refuse(database, call, "access_denied", SETUP_CODE_GONE)
            )
    request.session.clear()
    request.session[AUTHORIZE] = [[name, value] for name, value in call.query]
    try:
        state = native_return_state(keys) if client_id != WEB_CLIENT_ID else None
        return await providers.start(request, config, state=state)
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
        return _restart_sign_in(request, settings, keys)
    call = _stored_authorization(settings.base_url, query)  # pyright: ignore[reportUnknownArgumentType]
    params = dict(call.query)
    if params.get(LOGIN_METHOD) != kind:
        return _restart_sign_in(request, settings, keys)
    setup_code = params.get(SETUP_CODE)
    if setup_code is not None:
        location = await _finish_setup(
            request, call, setup_code, kind, database, keys, server, providers
        )
    else:
        config = await provider_config(database, keys, kind)
        if config is None:
            return _restart_sign_in(request, settings, keys)
        try:
            identity = await providers.finish(request, config)
            async with database.system_session() as db:
                user_id = await accounts.sign_in(
                    db,
                    identity,
                    signup_mode=settings.signup_mode,
                    invite_code=params.get("invite"),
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


async def _provider_under_test(
    database: DatabaseDep, keys: KeysDep, setup_code: str, kind: str
) -> ProviderConfig | None:
    """The provider the setup screen entered for this code, if the code is valid."""
    async with database.system_session() as db:
        test = await setup.find_test(db, keys, setup_code)
    if test is None or test.config.kind != kind:
        return None
    return test.config


async def _finish_setup(
    request: Request,
    call: HttpCall,
    setup_code: str,
    kind: str,
    database: DatabaseDep,
    keys: KeysDep,
    server: OAuthServerDep,
    providers: LoginProvidersDep,
) -> str:
    """Back from a setup screen's test sign-in: save the provider, then sign the person in.

    Where to send the browser: the web app, with a code for the person who
    tested the provider, or with an error that says what happened.
    """
    async with database.system_session() as db:
        test = await setup.find_test(db, keys, setup_code)
    if test is None or test.config.kind != kind:
        return await server.refuse(database, call, "access_denied", SETUP_CODE_GONE)
    try:
        identity = await providers.finish(request, test.config)
    except ProviderError:
        log.info("setup_test_failed", setup_code_id=test.grant.code_id, kind=kind)
        return await server.refuse(database, call, "access_denied", SETUP_TEST_FAILED)
    try:
        async with database.system_session() as db:
            result = await setup.complete(db, keys, test.grant.code_id, test.config, identity)
    except SignInRefusedError as refused:
        log.info("setup_refused", setup_code_id=test.grant.code_id, reason=refused.refusal.name)
        return await server.refuse(database, call, "access_denied", refused.refusal.value)
    if result is None:
        return await server.refuse(database, call, "access_denied", SETUP_CODE_GONE)
    if result.user_id is None:
        return await server.refuse(database, call, "access_denied", SETUP_SAVED_FOR_SOMEONE_ELSE)
    return await server.authorize(database, call, result.user_id)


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
