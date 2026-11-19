"""Setup codes, which open /setup, and finishing setup (decisions 0005 and 0015).

A fresh instance has no login provider, so nobody can sign in. While it has no
users, the web server writes a setup code to its log at every start. Whoever
reads the log enters the code on /setup, adds a login provider and signs in
through it; that person becomes the admin. Two more ways issue a code:

- `teimerr setup-code` on the server, when the instance is locked out. Shell
  access already means control of the instance, so whoever finishes setup with
  such a code becomes an admin too.
- An admin's request from the app, to change the providers. The code goes into
  a link and lives a few minutes; finishing setup with it changes no accounts.

Codes are random, one-time and stored as hashes. A provider is saved only after
a test sign-in through it succeeds, so a mistyped secret can't lock anyone out.
Until then it waits on the code's row (`save_test`), its secret encrypted with
the instance key, and the sign-in through it names the code (`find_test`).
"""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.database import rows_affected
from teimerr.db.models import SetupCode, SetupPurpose
from teimerr.services import accounts, login_providers
from teimerr.services.accounts import Identity
from teimerr.services.keys import InstanceKeys, UnreadableCredentialError
from teimerr.services.login_providers import ProviderConfig
from teimerr.services.tokens import hash_secret

LIFETIMES: dict[SetupPurpose, timedelta] = {
    "start": timedelta(hours=24),
    "cli": timedelta(hours=1),
    "admin": timedelta(minutes=10),
}
# Crockford's base32: no I, L, O or U, so the code survives being read aloud or retyped.
_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_CODE_LENGTH = 20  # 100 bits
_GROUP = 5
_TYPOS = str.maketrans({"I": "1", "L": "1", "O": "0", "U": "V"})
# pg_advisory_xact_lock key for finishing setup; the migrations use another.
_SETUP_LOCK = 0x7465_696D_5345_5450  # "teimSETP"

log = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IssuedCode:
    code: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class SetupGrant:
    """A valid setup code: the right to change this instance's login providers."""

    code_id: UUID
    purpose: SetupPurpose
    created_by: UUID | None


@dataclass(frozen=True, slots=True)
class SetupTest:
    """A valid setup code and the provider its holder is testing."""

    grant: SetupGrant
    config: ProviderConfig


@dataclass(frozen=True, slots=True)
class SetupResult:
    user_id: UUID | None
    became_admin: bool


def normalize(code: str) -> str:
    """Upper case, without spaces or dashes, with look-alike letters read as digits."""
    return "".join(code.split()).replace("-", "").upper().translate(_TYPOS)


def new_code() -> str:
    """20 characters of Crockford base32 in groups of five: 100 random bits."""
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(_CODE_LENGTH))
    return "-".join(raw[i : i + _GROUP] for i in range(0, _CODE_LENGTH, _GROUP))


async def issue(
    db: AsyncSession, purpose: SetupPurpose, *, created_by: UUID | None = None
) -> IssuedCode:
    code = new_code()
    row = SetupCode(
        code_hash=hash_secret(normalize(code)),
        purpose=purpose,
        created_by=created_by,
        expires_at=datetime.now(UTC) + LIFETIMES[purpose],
    )
    db.add(row)
    await db.flush()
    log.info("setup_code_issued", setup_code_id=row.id, purpose=purpose, created_by=created_by)
    return IssuedCode(code=code, expires_at=row.expires_at)


async def check(db: AsyncSession, code: str) -> SetupGrant | None:
    """The grant for an unused, unexpired code. A code from first start works only until
    the first user exists."""
    return await _find(db, SetupCode.code_hash == hash_secret(normalize(code)))


async def check_id(db: AsyncSession, code_id: UUID) -> SetupGrant | None:
    return await _find(db, SetupCode.id == code_id)


async def save_test(
    db: AsyncSession, keys: InstanceKeys, code: str, config: ProviderConfig
) -> SetupGrant | None:
    """Keep the provider to test on the code's row, replacing an earlier one.

    None if the code isn't valid. The provider is saved for real by `complete`,
    once a sign-in through it succeeds.
    """
    row = await _find_row(db, SetupCode.code_hash == hash_secret(normalize(code)), lock=True)
    if row is None:
        return None
    ciphertext, key_version = keys.encrypt(config.client_secret)
    row.test_kind = config.kind
    row.test_issuer = config.issuer
    row.test_client_id = config.client_id
    row.test_client_secret_ct = ciphertext
    row.test_key_version = key_version
    await db.flush()
    log.info("setup_test_saved", setup_code_id=row.id, kind=config.kind)
    return _grant(row)


async def find_test(db: AsyncSession, keys: InstanceKeys, code: str) -> SetupTest | None:
    """The valid code and the provider saved for its test, if both exist.

    None too if SECRET_KEY changed since the provider was saved: enter it again.
    """
    row = await _find_row(db, SetupCode.code_hash == hash_secret(normalize(code)))
    if (
        row is None
        or row.test_kind is None
        or row.test_client_id is None
        or row.test_client_secret_ct is None
        or row.test_key_version is None
    ):
        return None
    try:
        secret = keys.decrypt(row.test_client_secret_ct, row.test_key_version)
    except UnreadableCredentialError:
        return None
    config = ProviderConfig(
        kind=row.test_kind,
        client_id=row.test_client_id,
        client_secret=secret,
        issuer=row.test_issuer,
    )
    return SetupTest(grant=_grant(row), config=config)


async def _find(db: AsyncSession, where: object, *, lock: bool = False) -> SetupGrant | None:
    row = await _find_row(db, where, lock=lock)
    return None if row is None else _grant(row)


async def _find_row(db: AsyncSession, where: object, *, lock: bool = False) -> SetupCode | None:
    query = select(SetupCode).where(
        where,  # pyright: ignore[reportArgumentType] - a SQL condition
        SetupCode.used_at.is_(None),
        SetupCode.expires_at > func.now(),
    )
    row = await db.scalar(query.with_for_update() if lock else query)
    if row is None or (row.purpose == "start" and await accounts.any_users(db)):
        return None
    return row


def _grant(row: SetupCode) -> SetupGrant:
    return SetupGrant(code_id=row.id, purpose=row.purpose, created_by=row.created_by)


async def complete(
    db: AsyncSession,
    keys: InstanceKeys,
    code_id: UUID,
    config: ProviderConfig,
    identity: Identity,
) -> SetupResult | None:
    """Save the provider the admin just signed in through, and settle who is admin.

    None if the code was used or expired in the meantime. Who signed in:
    - on an instance without users: the first admin;
    - with a code from `teimerr setup-code`: an admin, as a new user if the
      login is new to this instance;
    - with an admin's link: nobody changes. A login new to the instance stays
      unknown, so testing with someone else's account gives them nothing.
    """
    # One setup finishes at a time: two people with two first-start codes must
    # not both find no users and both become the first admin.
    await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _SETUP_LOCK})
    grant = await _find(db, SetupCode.id == code_id, lock=True)
    if grant is None:
        return None
    # The provider under test is saved for real below; the code keeps no copy.
    await db.execute(
        update(SetupCode)
        .where(SetupCode.id == code_id)
        .values(
            used_at=func.now(),
            test_kind=None,
            test_issuer=None,
            test_client_id=None,
            test_client_secret_ct=None,
            test_key_version=None,
        )
    )
    await login_providers.save(db, keys, config, updated_by=grant.created_by)

    user_id = await accounts.find_user(db, identity)
    result = SetupResult(user_id=user_id, became_admin=False)
    if not await accounts.any_users(db):
        user_id = await accounts.create_user(db, identity, role="admin")
        result = SetupResult(user_id=user_id, became_admin=True)
    elif grant.purpose == "cli":
        if user_id is None:
            user_id = await accounts.create_user(db, identity, role="admin")
        else:
            await accounts.make_admin(db, user_id)
        result = SetupResult(user_id=user_id, became_admin=True)
    log.info(
        "setup_completed",
        setup_code_id=code_id,
        kind=config.kind,
        user_id=result.user_id,
        became_admin=result.became_admin,
    )
    return result


async def delete_spent(db: AsyncSession) -> int:
    """Codes that were used or expired. For housekeeping."""
    return await rows_affected(
        db,
        delete(SetupCode).where(
            or_(SetupCode.used_at.is_not(None), SetupCode.expires_at <= func.now())
        ),
    )


async def first_start_code(db: AsyncSession) -> IssuedCode | None:
    """A new setup code if the instance has no users yet, for the server's log."""
    if await accounts.any_users(db):
        return None
    return await issue(db, "start")
