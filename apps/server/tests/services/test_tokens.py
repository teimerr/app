import time
import uuid

import pytest
from cryptography.hazmat.primitives import serialization

from support import TEST_SECRET_KEY, make_settings
from teimerr.services.keys import InstanceKeys, UnreadableCredentialError
from teimerr.services.tokens import (
    ACCESS_TOKEN_SECONDS,
    AccessClaims,
    hash_secret,
    issue_access_token,
    new_secret,
    verify_access_token,
)

ISSUER = "https://teimerr.example"
DATABASE_URL = "postgresql://teimerr@db/teimerr"


def _keys(secret: str = TEST_SECRET_KEY) -> InstanceKeys:
    return InstanceKeys.from_settings(make_settings(DATABASE_URL, secret_key=secret))


def _raw(keys: InstanceKeys) -> bytes:
    return keys.signing_key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
    )


def test_keys_follow_from_the_secret_and_differ_by_purpose() -> None:
    first, again, other = _keys(), _keys(), _keys("x" * 40)

    assert _raw(first) == _raw(again)
    assert _raw(first) != _raw(other)
    assert first.cookie_secret != other.cookie_secret
    assert first.cookie_secret != _raw(first).hex()
    assert first.rate_limit_bucket("login", "10.0.0.1") == again.rate_limit_bucket(
        "login", "10.0.0.1"
    )
    assert first.rate_limit_bucket("login", "10.0.0.1") != first.rate_limit_bucket(
        "token", "10.0.0.1"
    )


def test_credentials_decrypt_only_with_the_same_secret() -> None:
    ciphertext, version = _keys().encrypt("client-secret")

    assert _keys().decrypt(ciphertext, version) == "client-secret"
    assert b"client-secret" not in ciphertext
    with pytest.raises(UnreadableCredentialError):
        _keys("y" * 40).decrypt(ciphertext, version)
    with pytest.raises(UnreadableCredentialError):
        _keys().decrypt(ciphertext, version + 1)


def _token(keys: InstanceKeys, **overrides: object) -> tuple[str, AccessClaims]:
    claims = AccessClaims(user_id=uuid.uuid7(), session_id=uuid.uuid7(), client_id="teimerr-ios")
    token = issue_access_token(
        keys,
        str(overrides.get("issuer", ISSUER)),
        user_id=claims.user_id,
        session_id=claims.session_id,
        client_id=claims.client_id,
        now=overrides.get("now"),  # pyright: ignore[reportArgumentType]
    )
    return token, claims


def test_an_access_token_carries_the_user_and_session() -> None:
    token, claims = _token(_keys())

    assert verify_access_token(_keys(), ISSUER, token) == claims


def test_an_access_token_expires_after_15_minutes() -> None:
    issued = int(time.time()) - ACCESS_TOKEN_SECONDS - 60
    token, _ = _token(_keys(), now=issued)

    assert verify_access_token(_keys(), ISSUER, token) is None


@pytest.mark.parametrize(
    ("keys", "issuer"),
    [(_keys("z" * 40), ISSUER), (_keys(), "https://other.example")],
    ids=["other key", "other issuer"],
)
def test_tokens_from_elsewhere_are_refused(keys: InstanceKeys, issuer: str) -> None:
    token, _ = _token(_keys())

    assert verify_access_token(keys, issuer, token) is None


def test_a_tampered_token_is_refused() -> None:
    token, _ = _token(_keys())
    header, payload, signature = token.split(".")
    tampered = f"{header}.{payload[:-2]}AA.{signature}"

    assert verify_access_token(_keys(), ISSUER, tampered) is None
    assert verify_access_token(_keys(), ISSUER, "not.a.token") is None


def test_secrets_are_long_and_stored_as_hashes() -> None:
    secret = new_secret()

    assert len(secret) >= 43
    assert new_secret() != secret
    assert hash_secret(secret) == hash_secret(secret)
    assert len(hash_secret(secret)) == 32
