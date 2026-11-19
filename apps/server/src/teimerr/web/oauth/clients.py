"""Teimerr's own apps, the only clients its authorization server knows.

They are fixed in code rather than registered: one per platform, all public
clients (no secret), so PKCE is what protects their codes. Each has exactly
one redirect URI.
"""

from dataclasses import dataclass

from teimerr.db.models import Client

# Where the native apps receive the code: the app's URL scheme (expo-auth-session).
NATIVE_REDIRECT_URI = "teimerr://auth"
WEB_CLIENT_ID = "teimerr-web"


@dataclass(frozen=True, slots=True)
class AppClient:
    client_id: str
    platform: Client
    redirect_uri: str


def app_clients(base_url: str) -> tuple[AppClient, ...]:
    return (
        AppClient("teimerr-ios", "ios", NATIVE_REDIRECT_URI),
        AppClient("teimerr-android", "android", NATIVE_REDIRECT_URI),
        # The web app is served by this server (0.7), so it shares its origin.
        AppClient(WEB_CLIENT_ID, "web", f"{base_url}/auth"),
    )
