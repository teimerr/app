"""Every key the server uses, derived from SECRET_KEY (decision 0020).

Self-hosters set one secret. HKDF turns it into independent keys, one per
purpose, so a key from one purpose is useless for another:

- the Ed25519 key that signs access tokens;
- the key that encrypts stored credentials (login providers' client secrets);
- the key that signs the login flow cookie;
- the key that turns client addresses into rate-limit buckets.

Changing SECRET_KEY makes stored client secrets unreadable, so the admin
enters them again on /setup (`teimerr setup-code` opens it). Access tokens
signed with the old key stop working; apps refresh and get new ones.
"""

import base64
import hashlib
import hmac
from dataclasses import dataclass
from typing import Self

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from teimerr.settings import Settings

# Stored next to each encrypted value. Only one key exists so far; a second
# version arrives with key rotation (Phase 2, connected accounts).
CREDENTIAL_KEY_VERSION = 1


class UnreadableCredentialError(Exception):
    """A stored credential can't be decrypted: SECRET_KEY changed since it was saved."""


def _derive(secret: bytes, purpose: str) -> bytes:
    hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=f"teimerr {purpose}".encode())
    return hkdf.derive(secret)


@dataclass(frozen=True, slots=True)
class InstanceKeys:
    signing_key: Ed25519PrivateKey
    cookie_secret: str
    _credentials: MultiFernet
    _rate_limit_key: bytes

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        secret = settings.secret_key.get_secret_value().encode()
        credentials = Fernet(base64.urlsafe_b64encode(_derive(secret, "credential encryption")))
        return cls(
            signing_key=Ed25519PrivateKey.from_private_bytes(_derive(secret, "access tokens")),
            cookie_secret=_derive(secret, "flow cookie").hex(),
            _credentials=MultiFernet([credentials]),
            _rate_limit_key=_derive(secret, "rate limits"),
        )

    def encrypt(self, value: str) -> tuple[bytes, int]:
        """The ciphertext and the key version to store with it."""
        return self._credentials.encrypt(value.encode()), CREDENTIAL_KEY_VERSION

    def decrypt(self, ciphertext: bytes, key_version: int) -> str:
        if key_version != CREDENTIAL_KEY_VERSION:
            raise UnreadableCredentialError(f"no key for version {key_version}")
        try:
            return self._credentials.decrypt(ciphertext).decode()
        except InvalidToken:
            raise UnreadableCredentialError("SECRET_KEY changed since it was saved") from None

    def rate_limit_bucket(self, name: str, client: str) -> bytes:
        """A stable key for one client address and limit, from which the address can't be read."""
        message = f"{name}\0{client}".encode()
        return hmac.new(self._rate_limit_key, message, hashlib.sha256).digest()
