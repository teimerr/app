"""/setup: add or change the login provider (decisions 0005 and 0015).

1. The admin enters a setup code (from the log, `teimerr setup-code`, or a
   link the app's admin screen opens).
2. They enter the provider's client and are sent to sign in through it.
3. Back at the provider callback, the provider is saved only now that it
   worked, and on a new instance the person becomes the admin.

Forms check that they were posted from this server's own pages.
"""

import base64
from typing import cast
from uuid import UUID

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response

from teimerr.db.database import Database
from teimerr.services import rate_limits, setup
from teimerr.services.accounts import SignInRefusedError
from teimerr.services.keys import InstanceKeys, UnreadableCredentialError
from teimerr.services.login_providers import SETUP_KINDS, ProviderConfig
from teimerr.services.setup import SetupGrant
from teimerr.settings import Settings
from teimerr.web import pages
from teimerr.web.auth import rate_limited
from teimerr.web.deps import DatabaseDep, KeysDep, LoginProvidersDep, SettingsDep
from teimerr.web.flow import PURPOSE, SETUP
from teimerr.web.oauth.providers import LoginProviders, ProviderError

# Longer than any client ID or secret a provider issues.
_FIELD_LENGTH = 512

router = APIRouter(include_in_schema=False)
log = structlog.stdlib.get_logger(__name__)

_WRONG_CODE = (
    "That code is wrong, used or expired. Codes from the log last a day; "
    "get a new one with `teimerr setup-code`."
)
_TEST_FAILED = "The test sign-in didn't work. Check the client ID, the secret and the redirect URI."


def _from_this_server(request: Request, base_url: str) -> bool:
    origin = request.headers.get("origin")
    return origin is None or origin == base_url


def _cross_site() -> Response:
    return pages.message("Not allowed", "This form can only be sent from this server.", status=403)


def _state(request: Request) -> dict[str, object]:
    """What /setup keeps in the flow cookie: the code's ID, then the client being tested."""
    state = request.session.get(SETUP)
    return cast(dict[str, object], state) if isinstance(state, dict) else {}


def _code_id(state: dict[str, object]) -> UUID | None:
    try:
        return UUID(str(state["code_id"]))
    except KeyError, ValueError:
        return None


async def _grant(request: Request, database: Database) -> SetupGrant | None:
    code_id = _code_id(_state(request))
    if code_id is None:
        return None
    async with database.system_session() as db:
        return await setup.check_id(db, code_id)


async def _open(request: Request, database: Database, code: str) -> Response:
    async with database.system_session() as db:
        grant = await setup.check(db, code)
    if grant is None:
        return pages.page("setup_code.html", status=400, title="Set up", error=_WRONG_CODE)
    request.session.clear()
    request.session[SETUP] = {"code_id": str(grant.code_id)}
    return RedirectResponse("/setup/provider", status_code=303)


@router.get("/setup", dependencies=[rate_limited(rate_limits.SETUP, answer="page")])
async def setup_page(request: Request, database: DatabaseDep) -> Response:
    if code := request.query_params.get("code"):
        # The admin screen's link carries its code.
        return await _open(request, database, code)
    return pages.page("setup_code.html", title="Set up", error=None)


@router.post("/setup", dependencies=[rate_limited(rate_limits.SETUP, answer="page")])
async def enter_code(request: Request, database: DatabaseDep, settings: SettingsDep) -> Response:
    if not _from_this_server(request, settings.base_url):
        return _cross_site()
    async with request.form() as form:
        code = form.get("code")
    return await _open(request, database, code if isinstance(code, str) else "")


def _provider_form(
    providers: LoginProviders, *, status: int = 200, error: str | None = None, client_id: str = ""
) -> Response:
    return pages.page(
        "setup_provider.html",
        status=status,
        title="Login provider",
        redirect_uri=providers.redirect_uri("google"),
        error=error,
        client_id=client_id,
    )


@router.get("/setup/provider", dependencies=[rate_limited(rate_limits.SETUP, answer="page")])
async def provider_form(
    request: Request, database: DatabaseDep, providers: LoginProvidersDep
) -> Response:
    if await _grant(request, database) is None:
        return RedirectResponse("/setup", status_code=303)
    return _provider_form(providers)


@router.post("/setup/provider", dependencies=[rate_limited(rate_limits.SETUP, answer="page")])
async def test_provider(
    request: Request,
    database: DatabaseDep,
    settings: SettingsDep,
    keys: KeysDep,
    providers: LoginProvidersDep,
) -> Response:
    if not _from_this_server(request, settings.base_url):
        return _cross_site()
    grant = await _grant(request, database)
    if grant is None:
        return RedirectResponse("/setup", status_code=303)
    async with request.form() as form:
        fields = {
            name: str(form.get(name) or "").strip()
            for name in ("kind", "client_id", "client_secret")
        }
    kind = fields["kind"]
    if kind not in SETUP_KINDS:
        return _provider_form(providers, status=400, error="Choose a login provider.")
    if not fields["client_id"] or not fields["client_secret"]:
        return _provider_form(
            providers,
            status=400,
            error="Enter both the client ID and the client secret.",
            client_id=fields["client_id"][:_FIELD_LENGTH],
        )
    if len(fields["client_id"]) > _FIELD_LENGTH or len(fields["client_secret"]) > _FIELD_LENGTH:
        return _provider_form(
            providers, status=400, error="That doesn't look like an OAuth client."
        )

    config = ProviderConfig(
        kind=kind,
        client_id=fields["client_id"],
        client_secret=fields["client_secret"],
    )
    # The secret waits in the flow cookie until the test sign-in succeeds, encrypted.
    ciphertext, key_version = keys.encrypt(config.client_secret)
    request.session[SETUP] = {
        "code_id": str(grant.code_id),
        "kind": config.kind,
        "client_id": config.client_id,
        "client_secret_ct": base64.b64encode(ciphertext).decode(),
        "key_version": key_version,
    }
    request.session[PURPOSE] = "setup"
    try:
        return await providers.start(request, config)
    except ProviderError as error:
        return _provider_form(providers, status=502, error=str(error), client_id=config.client_id)


def _candidate(state: dict[str, object], keys: InstanceKeys, kind: str) -> ProviderConfig | None:
    """The client under test, if the callback is for its kind."""
    if kind not in SETUP_KINDS or state.get("kind") != kind:
        return None
    try:
        secret = keys.decrypt(
            base64.b64decode(str(state["client_secret_ct"])), int(str(state["key_version"]))
        )
    except KeyError, ValueError, UnreadableCredentialError:
        return None
    return ProviderConfig(kind=kind, client_id=str(state["client_id"]), client_secret=secret)


async def finish(
    request: Request,
    kind: str,
    database: Database,
    settings: Settings,
    keys: InstanceKeys,
    providers: LoginProviders,
) -> Response:
    """The provider's callback during setup: the test sign-in is back."""
    state = _state(request)
    config = _candidate(state, keys, kind)
    code_id = _code_id(state)
    if config is None or code_id is None:
        return pages.start_again()
    try:
        identity = await providers.finish(request, config)
    except ProviderError:
        return _provider_form(
            providers,
            status=400,
            error=_TEST_FAILED,
            client_id=config.client_id,
        )
    try:
        async with database.system_session() as db:
            result = await setup.complete(db, keys, code_id, config, identity)
    except SignInRefusedError as refused:
        return pages.message("Setup didn't finish", refused.refusal.value, status=400)
    request.session.clear()
    if result is None:
        return pages.message(
            "Setup code expired",
            "Start again with a new setup code.",
            status=400,
            next_url="/setup",
            next_label="Start again",
        )
    return pages.page(
        "setup_done.html",
        title="Set up",
        provider_name=pages.PROVIDER_NAMES[config.kind],
        became_admin=result.became_admin,
        server=settings.base_url,
    )
