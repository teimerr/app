"""Access tokens, and the random secrets behind refresh tokens, codes and invites.

An access token is a JWT (RFC 9068 style) signed with the instance's Ed25519
key and valid for 15 minutes. It names the user and the device session; the
API also checks that the session is still active, so revoking a session or
deleting the account ends its tokens at once.

Every other secret the server hands out is 256 random bits, stored only as a
SHA-256 hash. Hashing without a key is enough for values that can't be guessed.
"""

import hashlib
import secrets
import time
from dataclasses import dataclass
from uuid import UUID

from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import OKPKey
from joserfc.jwt import JWTClaimsRegistry

from teimerr.services.keys import InstanceKeys

ACCESS_TOKEN_SECONDS = 15 * 60
ACCESS_TOKEN_TYPE = "at+jwt"  # noqa: S105 - the JWT type, not a secret
# RFC 9864's fully specified name for EdDSA over Ed25519.
_ALGORITHM = "Ed25519"
# Clocks of several web processes may disagree slightly.
_LEEWAY_SECONDS = 30


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: UUID
    session_id: UUID
    client_id: str


def issue_access_token(
    keys: InstanceKeys,
    issuer: str,
    *,
    user_id: UUID,
    session_id: UUID,
    client_id: str,
    now: int | None = None,
) -> str:
    issued_at = int(time.time()) if now is None else now
    claims = {
        "iss": issuer,
        "aud": issuer,
        "sub": str(user_id),
        "sid": str(session_id),
        "client_id": client_id,
        "iat": issued_at,
        "exp": issued_at + ACCESS_TOKEN_SECONDS,
    }
    header = {"alg": _ALGORITHM, "typ": ACCESS_TOKEN_TYPE}
    return jwt.encode(header, claims, OKPKey.import_key(keys.signing_key), algorithms=[_ALGORITHM])


def verify_access_token(
    keys: InstanceKeys, issuer: str, token: str, *, now: int | None = None
) -> AccessClaims | None:
    """The token's claims, or None if it isn't a valid, unexpired token from this server."""
    public_key = OKPKey.import_key(keys.signing_key.public_key())
    registry = JWTClaimsRegistry(
        now=now,
        leeway=_LEEWAY_SECONDS,
        iss={"essential": True, "value": issuer},
        aud={"essential": True, "value": issuer},
        sub={"essential": True},
        sid={"essential": True},
        client_id={"essential": True},
        exp={"essential": True},
    )
    try:
        decoded = jwt.decode(token, public_key, algorithms=[_ALGORITHM])
        if decoded.header.get("typ") != ACCESS_TOKEN_TYPE:
            return None
        registry.validate(decoded.claims)
        return AccessClaims(
            user_id=UUID(str(decoded.claims["sub"])),
            session_id=UUID(str(decoded.claims["sid"])),
            client_id=str(decoded.claims["client_id"]),
        )
    except JoseError, ValueError:
        return None


def new_secret() -> str:
    """256 random bits, URL-safe: for refresh tokens, authorization codes and invites."""
    return secrets.token_urlsafe(32)


def hash_secret(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()
