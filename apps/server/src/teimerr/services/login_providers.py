"""The login providers an admin entered on /setup (decision 0015).

One row per kind, with the client secret encrypted by the instance key. Only
teimerr_system reads them. Phase 0 offers Google; generic OIDC and Sign in
with Apple follow in Phase 1.
"""

from dataclasses import dataclass
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.models import LoginKind, LoginProvider
from teimerr.services.keys import InstanceKeys

GOOGLE_ISSUER = "https://accounts.google.com"
# What the setup page offers. The table also allows `oidc`, which Phase 1 adds here.
SETUP_KINDS: tuple[LoginKind, ...] = ("google",)

log = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    kind: LoginKind
    client_id: str
    client_secret: str
    issuer: str | None = None

    @property
    def metadata_url(self) -> str:
        """Where the provider publishes its endpoints and keys (OpenID Connect Discovery)."""
        issuer = GOOGLE_ISSUER if self.kind == "google" else self.issuer
        return f"{issuer}/.well-known/openid-configuration"


async def configured_kinds(db: AsyncSession) -> list[LoginKind]:
    rows = await db.scalars(select(LoginProvider.kind).order_by(LoginProvider.kind))
    return list(rows)


async def load(db: AsyncSession, keys: InstanceKeys, kind: LoginKind) -> ProviderConfig | None:
    """The provider's settings with its secret decrypted, if this instance has one of the kind.

    Raises UnreadableCredentialError if SECRET_KEY changed since it was saved.
    """
    row = await db.scalar(select(LoginProvider).where(LoginProvider.kind == kind))
    if row is None:
        return None
    return ProviderConfig(
        kind=row.kind,
        client_id=row.client_id,
        client_secret=keys.decrypt(row.client_secret_ct, row.key_version),
        issuer=row.issuer,
    )


async def save(
    db: AsyncSession, keys: InstanceKeys, config: ProviderConfig, *, updated_by: UUID | None
) -> None:
    """Add the provider, or replace the one of the same kind."""
    ciphertext, key_version = keys.encrypt(config.client_secret)
    values = {
        "kind": config.kind,
        "issuer": config.issuer,
        "client_id": config.client_id,
        "client_secret_ct": ciphertext,
        "key_version": key_version,
        "updated_by": updated_by,
    }
    statement = insert(LoginProvider).values(values)
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[LoginProvider.kind],
            set_={
                **{key: statement.excluded[key] for key in values},
                "updated_at": statement.excluded.updated_at,
            },
        )
    )
    log.info("login_provider_saved", kind=config.kind, updated_by=updated_by)
