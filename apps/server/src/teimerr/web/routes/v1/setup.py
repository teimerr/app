"""What the web app's setup screen calls (decisions 0005, 0015 and 0022).

1. `POST /setup/code`: the admin enters a setup code, from the log,
   `teimerr setup-code`, or a link from the app's admin screen. The answer
   lists the login providers to choose from and the redirect URI to register.
2. `PUT /setup/provider`: the provider's client, kept on the code until the
   test sign-in through it succeeds.
3. The test sign-in: the web app opens `/oauth/authorize` naming the code
   (`setup_code`). Coming back from the provider, the server saves the
   provider, settles who is admin, and signs the web app in as that person
   (`teimerr.web.routes.oauth`).

The code is the only credential: these routes need no session, and every call
sends the code again. They count against a tight per-address limit.
"""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from teimerr.db.models import LoginKind, SetupPurpose
from teimerr.services import login_providers, rate_limits, setup
from teimerr.services.login_providers import ProviderConfig
from teimerr.web.auth import rate_limited
from teimerr.web.deps import DatabaseDep, KeysDep, LoginProvidersDep
from teimerr.web.errors import ApiError

# Longer than any client ID or secret a provider issues.
_FIELD_LENGTH = 512
_CODE_LENGTH = 64

router = APIRouter(
    prefix="/setup",
    tags=["setup"],
    dependencies=[rate_limited(rate_limits.SETUP, answer="api")],
)

SetupCodeText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=_CODE_LENGTH)
]
Field512 = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=_FIELD_LENGTH)
]

WRONG_CODE = (
    "That setup code is wrong, used or expired. Codes from the log last a day; "
    "`teimerr setup-code` on the server prints a new one."
)


class SetupCodeEntry(BaseModel):
    code: SetupCodeText = Field(description="As the log or the link shows it; dashes optional")


class SetupProviderChoice(BaseModel):
    kind: LoginKind
    redirect_uri: str = Field(description="Register this with the provider before testing")


class SetupInfo(BaseModel):
    purpose: SetupPurpose = Field(
        description=(
            "start: the first admin sets up a new server. cli: from `teimerr setup-code`; "
            "whoever finishes becomes an admin. admin: an admin changes the provider."
        )
    )
    providers: list[SetupProviderChoice] = Field(description="The kinds of provider to choose from")
    configured: list[LoginKind] = Field(description="The providers this server has now")


class SetupProvider(BaseModel):
    code: SetupCodeText
    kind: LoginKind
    client_id: Field512
    client_secret: Field512


@router.post("/code")
async def enter_code(
    body: SetupCodeEntry, database: DatabaseDep, providers: LoginProvidersDep
) -> SetupInfo:
    """Check a setup code; what the setup screen offers next."""
    async with database.system_session() as db:
        grant = await setup.check(db, body.code)
        configured = await login_providers.configured_kinds(db)
    if grant is None:
        raise ApiError(404, WRONG_CODE)
    return SetupInfo(
        purpose=grant.purpose,
        providers=[
            SetupProviderChoice(kind=kind, redirect_uri=providers.redirect_uri(kind))
            for kind in login_providers.SETUP_KINDS
        ],
        configured=configured,
    )


@router.put("/provider", status_code=204)
async def provider_to_test(body: SetupProvider, database: DatabaseDep, keys: KeysDep) -> None:
    """Keep the provider to test with the code, replacing an earlier one.

    Nothing changes for sign-ins yet. Next, the web app signs in through the
    provider with `setup_code` on `/oauth/authorize`; only once that succeeds
    is the provider saved.
    """
    if body.kind not in login_providers.SETUP_KINDS:
        raise ApiError(422, "This server can't set up that kind of provider yet.")
    config = ProviderConfig(
        kind=body.kind, client_id=body.client_id, client_secret=body.client_secret
    )
    async with database.system_session() as db:
        grant = await setup.save_test(db, keys, body.code, config)
    if grant is None:
        raise ApiError(404, WRONG_CODE)
