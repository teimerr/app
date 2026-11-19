"""The flow cookie: what a sign-in or setup remembers between its pages.

It holds the app's authorization request while the person is at the login
provider, authlib's `state`, `nonce` and PKCE verifier, and on /setup the
setup code's ID and the client being tested (its secret encrypted with the
instance key). Starlette signs it so it can't be changed, and it lasts 30
minutes. Only the login and setup pages use it; the API never reads it.

SameSite=Lax: the provider's redirect back is a top-level GET, which carries
it, while a form posted from another site doesn't.
"""

from starlette.middleware.sessions import SessionMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from teimerr.services.keys import InstanceKeys
from teimerr.settings import Settings

FLOW_COOKIE = "teimerr_flow"
FLOW_SECONDS = 30 * 60
FLOW_PATHS = ("/oauth/authorize", "/oauth/login/", "/oauth/callback/", "/setup")

# What the flow cookie holds.
AUTHORIZE = "authorize"  # the app's authorization request, as [name, value] pairs
PURPOSE = "purpose"  # where the provider's callback belongs: "login" or "setup"
SETUP = "setup"  # the setup code's ID, and the client being tested


class FlowCookieMiddleware:
    """Starlette's SessionMiddleware, on the flow pages only.

    The key comes from the instance settings, which the app reads when it
    starts, so the inner middleware is built on the first request.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._with_session: ASGIApp | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and str(scope["path"]).startswith(FLOW_PATHS):
            await self._session_app(scope)(scope, receive, send)
        else:
            await self.app(scope, receive, send)

    def _session_app(self, scope: Scope) -> ASGIApp:
        if self._with_session is None:
            state = scope["app"].state
            keys: InstanceKeys = state.keys
            settings: Settings = state.settings
            self._with_session = SessionMiddleware(
                self.app,
                secret_key=keys.cookie_secret,
                session_cookie=FLOW_COOKIE,
                max_age=FLOW_SECONDS,
                same_site="lax",
                https_only=settings.https,
            )
        return self._with_session
