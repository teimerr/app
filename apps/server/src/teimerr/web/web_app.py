"""The web app, served at `/` from its build (decision 0006).

`expo export --platform web` writes a single-page app: `index.html`, and
scripts and assets beside it. A GET for one of those files gets it; any other
GET outside the server's own paths gets `index.html`, and the app's router
shows the screen for the path. The server's own paths (`/api/`, `/oauth/`, the
health checks) never fall back, so a wrong API path stays a problem+json 404.

This is the router's fallback, reached only when no route matched the path:
a route that exists answers a wrong method with its 405 as before.

The web app holds the same origin as the API and the OAuth endpoints, so its
headers pin it there: scripts only from this server, no framing, and no
`Referer`, since setup and invite codes travel in its URLs.
"""

import stat

import anyio.to_thread
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from teimerr.settings import Settings

SERVER_PATHS = ("/api/", "/oauth/", "/healthz", "/readyz")
# Expo puts the bundles it hashes here; a new build gets new names.
_HASHED = "_expo/static/"
_INDEX = "index.html"


def content_security_policy(settings: Settings) -> str:
    """Everything from this server, plus the crash report address server-info hands out."""
    connect = ["'self'"]
    if settings.app_sentry_dsn is not None:
        connect.append(_origin(settings.app_sentry_dsn))
    return "; ".join(
        [
            "default-src 'self'",
            "script-src 'self'",
            # react-native-web writes its styles into <style> elements.
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "font-src 'self' data:",
            f"connect-src {' '.join(connect)}",
            "object-src 'none'",
            "base-uri 'none'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


def _origin(url: str) -> str:
    scheme, _, rest = url.partition("://")
    host = rest.split("/", 1)[0].rsplit("@", 1)[-1]
    return f"{scheme}://{host}"


class WebAppFallback:
    """The router's fallback: the web app's files, or its index.html, for GET and HEAD.

    `not_found` answers everything else, and every path when the server has no
    web app (`WEB_APP_DIR` unset). Settings are read when the app starts, so
    the files are looked up on the first request.
    """

    def __init__(self, not_found: ASGIApp) -> None:
        self._not_found = not_found
        self._files: StaticFiles | None = None
        self._headers: dict[str, str] = {}
        self._ready = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self._serves(scope):
            await self._not_found(scope, receive, send)
            return
        files = self._web_app(scope)
        if files is None:
            await self._not_found(scope, receive, send)
            return
        relative = str(scope["path"]).lstrip("/")
        full_path, found = await anyio.to_thread.run_sync(files.lookup_path, relative)
        if found is None or not stat.S_ISREG(found.st_mode):
            relative = _INDEX
            full_path, found = await anyio.to_thread.run_sync(files.lookup_path, _INDEX)
            if found is None:
                await self._not_found(scope, receive, send)
                return
        response: Response = FileResponse(full_path, stat_result=found)
        response.headers.update(self._headers)
        cache = (
            "public, max-age=31536000, immutable" if relative.startswith(_HASHED) else "no-cache"
        )
        response.headers["Cache-Control"] = cache
        await response(scope, receive, send)

    @staticmethod
    def _serves(scope: Scope) -> bool:
        if scope["type"] != "http" or scope["method"] not in {"GET", "HEAD"}:
            return False
        path = str(scope["path"])
        return not (path.startswith(SERVER_PATHS) or path == "/api")

    def _web_app(self, scope: Scope) -> StaticFiles | None:
        if not self._ready:
            settings: Settings = scope["app"].state.settings
            if settings.web_app_dir is not None:
                self._files = StaticFiles(directory=settings.web_app_dir)
                self._headers = {
                    "Content-Security-Policy": content_security_policy(settings),
                    "X-Frame-Options": "DENY",
                    "X-Content-Type-Options": "nosniff",
                    "Referrer-Policy": "no-referrer",
                }
            self._ready = True
        return self._files
