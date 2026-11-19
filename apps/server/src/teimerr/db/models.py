"""Tables, as SQLAlchemy models.

The migrations in `teimerr.db.migrations` create the schema, including what the
models can't express: roles, grants and row-level security.
test_models_match_migrations keeps the two in step, and test_schema checks
the conventions on the migrated database:

- Every table with user data has a `user_id` that references `users` with
  `ON DELETE CASCADE`, and an index that starts with it.
- A foreign key between two users' tables includes `user_id`, so a row can
  never point at another user's row.
- Keys come from `uuidv7()`, timestamps are `timestamptz`, documents are JSONB,
  and states are text with a CHECK constraint.
"""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    LargeBinary,
    MetaData,
    Text,
    UniqueConstraint,
    and_,
    func,
    null,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Names the migrations use too; Alembic compares indexes and constraints by name.
NAMING_CONVENTION = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}

type UserRole = Literal["admin", "member"]
type LoginKind = Literal["google", "oidc"]
type IdentityProvider = Literal["google", "apple", "oidc"]
type Client = Literal["ios", "android", "web"]
type PushPlatform = Literal["ios", "android"]
type TaskStatus = Literal["open", "done"]
type SetupPurpose = Literal["start", "cli", "admin"]


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    # Load server-generated values (keys, created_at, updated_at) with RETURNING
    # when a row is written. A session closes with its block, so a value left
    # to load later could never be read.
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 - SQLAlchemy reads this class attribute
    type_annotation_map = {  # noqa: RUF012 - SQLAlchemy reads this class attribute
        str: Text(),
        bytes: LargeBinary(),
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB(),
        # States are text with a CHECK constraint, never Postgres enums.
        UserRole: Text(),
        LoginKind: Text(),
        IdentityProvider: Text(),
        Client: Text(),
        PushPlatform: Text(),
        TaskStatus: Text(),
        SetupPurpose: Text(),
    }


def _one_of(column: str, values: tuple[str, ...]) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)


def _nullable(*args: Any) -> Any:
    """A nullable column. Without a value, the ORM writes NULL itself, so the
    attribute is loaded after the write instead of left to load later."""
    return mapped_column(*args, default=null())


Id = Annotated[UUID, mapped_column(primary_key=True, server_default=text("uuidv7()"))]
UserId = Annotated[UUID, mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)]
CreatedAt = Annotated[datetime, mapped_column(server_default=func.now())]


class User(Base):
    __tablename__ = "users"
    __table_args__ = (_one_of("role", ("admin", "member")),)

    id: Mapped[Id]
    email: Mapped[str]
    display_name: Mapped[str | None] = _nullable()
    role: Mapped[UserRole] = mapped_column(server_default="member")
    created_at: Mapped[CreatedAt]


class UserSettings(Base):
    __tablename__ = "user_settings"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    timezone: Mapped[str] = mapped_column(server_default="UTC")
    locale: Mapped[str] = mapped_column(server_default="en")
    working_hours: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class AuthIdentity(Base):
    """A login at an identity provider. `sub` is unique only within its issuer."""

    __tablename__ = "auth_identities"
    __table_args__ = (
        _one_of("provider", ("google", "apple", "oidc")),
        UniqueConstraint("issuer", "subject"),
    )

    id: Mapped[Id]
    user_id: Mapped[UserId]
    provider: Mapped[IdentityProvider]
    issuer: Mapped[str]
    subject: Mapped[str]
    email: Mapped[str | None] = _nullable()
    created_at: Mapped[CreatedAt]


class LoginProvider(Base):
    """An instance setting (decision 0015). Only teimerr_system can read it."""

    __tablename__ = "login_providers"
    __table_args__ = (
        _one_of("kind", ("google", "oidc")),
        CheckConstraint("(kind = 'oidc') = (issuer IS NOT NULL)", name="issuer"),
        UniqueConstraint("kind"),
    )

    id: Mapped[Id]
    kind: Mapped[LoginKind]
    issuer: Mapped[str | None] = _nullable()
    client_id: Mapped[str]
    client_secret_ct: Mapped[bytes]
    key_version: Mapped[int]
    updated_by: Mapped[UUID | None] = _nullable(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Invite(Base):
    """Instance-wide. teimerr_app reaches invites only as an admin."""

    __tablename__ = "invites"
    __table_args__ = (
        CheckConstraint("(used_by IS NULL) = (used_at IS NULL)", name="used"),
        UniqueConstraint("code_hash"),
    )

    id: Mapped[Id]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    email: Mapped[str | None] = _nullable()
    code_hash: Mapped[bytes]
    expires_at: Mapped[datetime]
    used_by: Mapped[UUID | None] = _nullable(ForeignKey("users.id", ondelete="CASCADE"))
    used_at: Mapped[datetime | None] = _nullable()
    created_at: Mapped[CreatedAt]


class DeviceSession(Base):
    """One signed-in device. Its ID stays the same while its refresh tokens rotate."""

    __tablename__ = "device_sessions"
    __table_args__ = (
        _one_of("client", ("ios", "android", "web")),
        # The target of composite foreign keys from other users' tables.
        UniqueConstraint("id", "user_id"),
    )

    id: Mapped[Id]
    user_id: Mapped[UserId]
    client: Mapped[Client]
    device_name: Mapped[str | None] = _nullable()
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime] = mapped_column(server_default=func.now())
    revoked_at: Mapped[datetime | None] = _nullable()
    created_at: Mapped[CreatedAt]

    @classmethod
    def active(cls) -> ColumnElement[bool]:
        """Neither revoked nor expired, by the database's clock."""
        return and_(cls.revoked_at.is_(None), cls.expires_at > func.now())


class RefreshToken(Base):
    """Every refresh token a session was given, as a hash.

    The unused one is current. A used one coming back means two parties hold
    the session's tokens, and the session is revoked.
    """

    __tablename__ = "refresh_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash"),
        ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["device_sessions.id", "device_sessions.user_id"],
            ondelete="CASCADE",
        ),
    )

    id: Mapped[Id]
    user_id: Mapped[UserId]
    session_id: Mapped[UUID] = mapped_column(index=True)
    token_hash: Mapped[bytes]
    used_at: Mapped[datetime | None] = _nullable()
    created_at: Mapped[CreatedAt]


class OAuthCode(Base):
    """A one-time authorization code from /oauth/authorize, kept as a hash until it is swapped."""

    __tablename__ = "oauth_codes"
    __table_args__ = (
        UniqueConstraint("code_hash"),
        _one_of("code_challenge_method", ("S256",)),
    )

    id: Mapped[Id]
    user_id: Mapped[UserId]
    code_hash: Mapped[bytes]
    client_id: Mapped[str]
    redirect_uri: Mapped[str]
    code_challenge: Mapped[str]
    code_challenge_method: Mapped[str]
    expires_at: Mapped[datetime]
    created_at: Mapped[CreatedAt]


class SetupCode(Base):
    """A one-time code that opens /setup. Instance-wide; only teimerr_system reads it.

    `test_*` is the login provider the code's holder is testing: saved to
    login_providers once a sign-in through it succeeds.
    """

    __tablename__ = "setup_codes"
    __table_args__ = (
        UniqueConstraint("code_hash"),
        _one_of("purpose", ("start", "cli", "admin")),
        CheckConstraint("(purpose = 'admin') = (created_by IS NOT NULL)", name="created_by"),
        _one_of("test_kind", ("google", "oidc")),
        CheckConstraint(
            "(test_kind IS NULL) = (test_client_id IS NULL) "
            "AND (test_kind IS NULL) = (test_client_secret_ct IS NULL) "
            "AND (test_kind IS NULL) = (test_key_version IS NULL) "
            "AND (test_issuer IS NULL OR test_kind = 'oidc')",
            name="test_provider",
        ),
    )

    id: Mapped[Id]
    code_hash: Mapped[bytes]
    purpose: Mapped[SetupPurpose]
    created_by: Mapped[UUID | None] = _nullable(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None] = _nullable()
    created_at: Mapped[CreatedAt]
    test_kind: Mapped[LoginKind | None] = _nullable()
    test_issuer: Mapped[str | None] = _nullable()
    test_client_id: Mapped[str | None] = _nullable()
    test_client_secret_ct: Mapped[bytes | None] = _nullable()
    test_key_version: Mapped[int | None] = _nullable()


class RateLimit(Base):
    """Requests per client address and window. `bucket` is a keyed hash, never the address."""

    __tablename__ = "rate_limits"
    __table_args__ = (UniqueConstraint("bucket", "window_start"),)

    id: Mapped[Id]
    bucket: Mapped[bytes]
    window_start: Mapped[datetime] = mapped_column(index=True)
    hits: Mapped[int]


class PushDevice(Base):
    __tablename__ = "push_devices"
    __table_args__ = (
        _one_of("platform", ("ios", "android")),
        # One token per signed-in device, and a token on one device only.
        UniqueConstraint("session_id"),
        UniqueConstraint("expo_token"),
        ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["device_sessions.id", "device_sessions.user_id"],
            ondelete="CASCADE",
        ),
    )

    id: Mapped[Id]
    user_id: Mapped[UserId]
    session_id: Mapped[UUID]
    platform: Mapped[PushPlatform]
    expo_token: Mapped[str]
    created_at: Mapped[CreatedAt]


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (_one_of("status", ("open", "done")),)

    id: Mapped[Id]
    user_id: Mapped[UserId]
    title: Mapped[str]
    status: Mapped[TaskStatus] = mapped_column(server_default="open")
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
