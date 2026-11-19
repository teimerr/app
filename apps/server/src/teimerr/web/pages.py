"""Server-rendered pages: login, setup and invites. Everything else is the app's.

Jinja escapes every value. Pages load nothing from elsewhere and run no
scripts, which the Content-Security-Policy enforces, and they can't be framed.
"""

from typing import Any

from fastapi.responses import HTMLResponse
from jinja2 import Environment, PackageLoader, StrictUndefined

from teimerr.db.models import LoginKind

PROVIDER_NAMES: dict[LoginKind, str] = {"google": "Google", "oidc": "your organization's login"}

_PAGE_HEADERS = {
    # form-action allows https: because a form may continue to the login provider.
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
        "form-action 'self' https:; frame-ancestors 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    # Not no-referrer: under it, browsers send `Origin: null` with form posts,
    # and the setup forms' origin check would refuse the server's own pages.
    # same-origin still tells other sites (the login provider) nothing.
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

_environment = Environment(
    loader=PackageLoader("teimerr.web", "templates"),
    autoescape=True,
    undefined=StrictUndefined,
)


def page(template: str, *, status: int = 200, **context: Any) -> HTMLResponse:
    html = _environment.get_template(template).render(provider_names=PROVIDER_NAMES, **context)
    return HTMLResponse(html, status_code=status, headers=_PAGE_HEADERS)


def message(
    title: str,
    text: str,
    *,
    status: int,
    next_url: str | None = None,
    next_label: str | None = None,
) -> HTMLResponse:
    return page(
        "message.html",
        status=status,
        title=title,
        message=text,
        next_url=next_url,
        next_label=next_label,
    )


def start_again(status: int = 400) -> HTMLResponse:
    return message(
        "Start again",
        "This sign-in has expired or was started elsewhere. Start again from the Teimerr app.",
        status=status,
    )
