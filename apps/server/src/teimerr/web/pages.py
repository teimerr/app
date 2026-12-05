"""The one page the server renders: an error during sign-in (decision 0022).

The browser passes through the server on its way to the login provider and
back, as redirects. It shows a page only when it can't go back to the app: the
app's request names an unknown client or redirect URI (RFC 6749 §4.1.2.1 rules
out redirecting there), the sign-in has expired and there is no app to send
the browser to, or the address is sending too many requests. Every other
screen belongs to the app.

The page takes its font and colors from the app's theme (`teimerr.web.theme`).
Jinja escapes every value. It loads nothing, runs no script and can't be framed.
"""

from collections.abc import Mapping

from fastapi.responses import HTMLResponse
from jinja2 import Environment, PackageLoader, StrictUndefined

from teimerr.web.theme import THEME

_PAGE_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

_environment = Environment(
    loader=PackageLoader("teimerr.web", "templates"),
    autoescape=True,
    undefined=StrictUndefined,
)


def error_page(
    title: str, message: str, *, status: int, headers: Mapping[str, str] | None = None
) -> HTMLResponse:
    html = _environment.get_template("error.html").render(
        title=title, message=message, theme_css=THEME.css()
    )
    return HTMLResponse(html, status_code=status, headers={**_PAGE_HEADERS, **(headers or {})})


def start_again() -> HTMLResponse:
    return error_page(
        "Start again",
        "This sign-in has expired or was started elsewhere. Start again from the Teimerr app.",
        status=400,
    )
