"""/invite: where an invite link lands (decision 0005).

The page hands the invite to the app, which starts sign-in with it. The code
travels in the query string, which the access log leaves out.
"""

from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import Response

from teimerr.services import invites, rate_limits
from teimerr.web import pages
from teimerr.web.auth import rate_limited
from teimerr.web.deps import DatabaseDep, SettingsDep

router = APIRouter(include_in_schema=False)


def invite_url(base_url: str, code: str) -> str:
    return f"{base_url}/invite?{urlencode({'code': code})}"


@router.get("/invite", dependencies=[rate_limited(rate_limits.LOGIN, answer="page")])
async def invite(request: Request, database: DatabaseDep, settings: SettingsDep) -> Response:
    code = request.query_params.get("code", "")
    async with database.system_session() as db:
        usable = bool(code) and await invites.is_open(db, code)
    if not usable:
        return pages.message(
            "This invite doesn't work",
            "It has been used, has expired, or was revoked. Ask for a new one.",
            status=404,
        )
    app_link = f"teimerr://invite?{urlencode({'server': settings.base_url, 'code': code})}"
    return pages.page("invite.html", server=settings.base_url, app_link=app_link)
