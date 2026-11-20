"""Instance settings, read from environment variables.

Only what the server needs to start lives here. Login providers are entered on
the setup page and stored in the database (decision 0015); per-user preferences
live in the database too. docs/configuration.md documents every field, and a
test keeps the two in step.
"""

import ipaddress
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sentry_sdk.utils import BadDsn, Dsn
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

# The database URL may name no driver or psycopg; the server always uses psycopg 3.
_DATABASE_SCHEMES = frozenset({"postgres", "postgresql", "postgresql+psycopg"})
# Plain http only on this machine: OAuth (RFC 8252 §7.3) and Google allow it there.
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
MIN_SECRET_KEY_LENGTH = 32

type SignupMode = Literal["open", "invite"]


class MissingSecretKeyError(Exception):
    def __init__(self) -> None:
        super().__init__(
            "SECRET_KEY is required: set it to at least 32 random characters, "
            "e.g. from `openssl rand -base64 32`"
        )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # `SENTRY_DSN=` in an .env file means "not set", not an empty DSN.
        env_ignore_empty=True,
        # Validation errors would otherwise echo DATABASE_URL, password included.
        hide_input_in_errors=True,
        frozen=True,
    )

    database_url: str = Field(
        description="Postgres connection URL: postgresql://user:password@host:5432/dbname",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = Field(
        default="json",
        description="json for production; console is easier to read during development",
    )
    sentry_dsn: str | None = Field(
        default=None,
        description="Sends the server's unhandled exceptions to Sentry or a compatible service",
    )
    sentry_environment: str = Field(
        default="production",
        description="Environment name on Sentry events, from the server and the app",
    )
    app_sentry_dsn: str | None = Field(
        default=None,
        description="Handed to the app through server-info; the app reports crashes only if set",
    )
    base_url: str = Field(
        default="http://localhost:8000",
        description="The address people and apps reach this server at, e.g. https://teimerr.example",
    )
    secret_key: SecretStr | None = Field(
        default=None,
        description="A random secret of at least 32 characters; `web` and `setup-code` need it",
    )
    signup_mode: SignupMode = Field(
        default="invite",
        description="invite: after the first admin, only with an invite link. open: anyone",
    )
    web_app_dir: Path | None = Field(
        default=None,
        description="The web app's build (`expo export --platform web`), served at /",
    )
    trusted_proxies: str = Field(
        default="127.0.0.1",
        description="Proxies whose X-Forwarded-For the server believes: addresses, networks or *",
    )

    @classmethod
    def from_env(cls) -> Self:
        # pyright can't see that BaseSettings fills required fields from the environment.
        return cls()  # pyright: ignore[reportCallIssue]

    @field_validator("database_url")
    @classmethod
    def _postgres_with_psycopg(cls, value: str) -> str:
        # SQLAlchemy's parser, not pydantic's PostgresDsn: it accepts libpq's
        # Unix-socket form, postgresql:///teimerr?host=/var/run/postgresql.
        try:
            url = make_url(value)
        except ArgumentError:
            raise ValueError("not a database URL") from None
        if url.drivername not in _DATABASE_SCHEMES:
            raise ValueError("use postgresql://; the server always connects with psycopg 3")
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_case(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("log_format", mode="before")
    @classmethod
    def _lower_case(cls, value: object) -> object:
        return value.lower() if isinstance(value, str) else value

    @field_validator("sentry_dsn", "app_sentry_dsn")
    @classmethod
    def _valid_dsn(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                Dsn(value)
            except BadDsn as error:
                raise ValueError(f"not a Sentry DSN: {error}") from None
        return value

    @field_validator("app_sentry_dsn")
    @classmethod
    def _https_for_phones(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError("phones send crash reports over the internet, so use an https:// DSN")
        return value

    @field_validator("base_url")
    @classmethod
    def _origin(cls, value: str) -> str:
        parts = urlsplit(value.strip())
        try:
            host = parts.hostname
            parts.port  # noqa: B018 - raises for a malformed port
        except ValueError:
            raise ValueError("not a URL") from None
        if parts.scheme not in {"https", "http"} or not host:
            raise ValueError("use the full address, e.g. https://teimerr.example")
        if parts.scheme == "http" and host not in _LOOPBACK_HOSTS:
            raise ValueError("use https://; login providers accept http only for localhost")
        if parts.path.strip("/") or parts.query or parts.fragment or parts.username:
            raise ValueError("use the server's origin only, without a path, e.g. https://host")
        return f"{parts.scheme}://{parts.netloc.lower()}"

    @field_validator("secret_key")
    @classmethod
    def _long_enough(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < MIN_SECRET_KEY_LENGTH:
            raise ValueError(
                f"use at least {MIN_SECRET_KEY_LENGTH} random characters, "
                "e.g. from `openssl rand -base64 32`"
            )
        return value

    @field_validator("web_app_dir")
    @classmethod
    def _built_web_app(cls, value: Path | None) -> Path | None:
        if value is not None and not (value / "index.html").is_file():
            raise ValueError(
                "no index.html there; build the web app with "
                "`pnpm --filter @teimerr/app web:export` and name its dist folder"
            )
        return value

    @field_validator("signup_mode", mode="before")
    @classmethod
    def _signup_lower_case(cls, value: object) -> object:
        return value.lower() if isinstance(value, str) else value

    @field_validator("trusted_proxies")
    @classmethod
    def _addresses(cls, value: str) -> str:
        entries = [entry.strip() for entry in value.split(",") if entry.strip()]
        for entry in entries:
            if entry == "*":
                continue
            try:
                ipaddress.ip_network(entry, strict=False)
            except ValueError:
                raise ValueError(f"{entry!r} is not an address or network") from None
        return ",".join(entries)

    @property
    def instance_secret(self) -> bytes:
        """SECRET_KEY, which every command but `migrate` needs (decision 0020)."""
        if self.secret_key is None:
            raise MissingSecretKeyError
        return self.secret_key.get_secret_value().encode()

    @property
    def sqlalchemy_url(self) -> URL:
        return make_url(self.database_url).set(drivername="postgresql+psycopg")

    @property
    def https(self) -> bool:
        return self.base_url.startswith("https://")
