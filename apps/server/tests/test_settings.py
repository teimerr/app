import pytest
from pydantic import ValidationError

from teimerr.settings import Settings

DATABASE_URL = "postgresql://teimerr:hunter2@db:5432/teimerr"


def test_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.example/1")

    settings = Settings.from_env()

    assert str(settings.database_url) == DATABASE_URL
    assert settings.log_level == "DEBUG"
    assert settings.sentry_dsn == "https://public@sentry.example/1"
    assert settings.app_sentry_dsn is None


def test_database_url_is_required() -> None:
    with pytest.raises(ValidationError, match="database_url"):
        Settings.from_env()


@pytest.mark.parametrize(
    "url",
    [
        "postgres://teimerr:hunter2@db:5432/teimerr",
        "postgresql://teimerr:hunter2@db:5432/teimerr",
        "postgresql+psycopg://teimerr:hunter2@db:5432/teimerr",
    ],
)
def test_database_url_always_uses_psycopg(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("DATABASE_URL", url)

    sqlalchemy_url = Settings.from_env().sqlalchemy_url

    assert sqlalchemy_url.drivername == "postgresql+psycopg"
    assert sqlalchemy_url.password == "hunter2"  # noqa: S105 - test value
    assert sqlalchemy_url.host == "db"


def test_database_url_can_name_a_unix_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql:///teimerr?host=/var/run/postgresql")

    sqlalchemy_url = Settings.from_env().sqlalchemy_url

    assert sqlalchemy_url.database == "teimerr"
    assert sqlalchemy_url.query == {"host": "/var/run/postgresql"}


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://u:hunter2@db/teimerr",
        "mysql://u:hunter2@db/teimerr",
        "not a url hunter2",
    ],
)
def test_other_databases_and_drivers_are_rejected_without_echoing_the_url(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)

    with pytest.raises(ValidationError) as error:
        Settings.from_env()

    assert "hunter2" not in str(error.value)


def test_an_empty_dsn_means_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("SENTRY_DSN", "")
    monkeypatch.setenv("APP_SENTRY_DSN", "")

    settings = Settings.from_env()

    assert settings.sentry_dsn is None
    assert settings.app_sentry_dsn is None


def test_a_malformed_dsn_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("SENTRY_DSN", "sentry.example/1")

    with pytest.raises(ValidationError, match="not a Sentry DSN"):
        Settings.from_env()


def test_the_app_dsn_must_use_https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("APP_SENTRY_DSN", "http://public@glitchtip.lan/1")

    with pytest.raises(ValidationError, match="https"):
        Settings.from_env()


def test_log_settings_ignore_case(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("LOG_FORMAT", "Console")

    settings = Settings.from_env()

    assert settings.log_level == "DEBUG"
    assert settings.log_format == "console"
