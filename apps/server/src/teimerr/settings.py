"""Instance settings, read from environment variables.

Only what the server needs to start lives here. Login providers are entered on
the setup page and stored in the database (decision 0015); per-user preferences
live in the database too. docs/configuration.md documents every field, and a
test keeps the two in step.
"""

from typing import Literal, Self

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sentry_sdk.utils import BadDsn, Dsn
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

# The database URL may name no driver or psycopg; the server always uses psycopg 3.
_DATABASE_SCHEMES = frozenset({"postgres", "postgresql", "postgresql+psycopg"})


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

    @property
    def sqlalchemy_url(self) -> URL:
        return make_url(self.database_url).set(drivername="postgresql+psycopg")
