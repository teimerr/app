import pytest
from pydantic import ValidationError

from teimerr.services.keys import InstanceKeys
from teimerr.settings import MissingSecretKeyError, Settings

DATABASE_URL = "postgresql://teimerr:hunter2@db:5432/teimerr"
SECRET_KEY = "a-random-secret-that-is-long-enough-123"  # noqa: S105 - test value


@pytest.fixture(autouse=True)
def _secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", SECRET_KEY)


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


def test_the_secret_key_must_be_long(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("SECRET_KEY", "too-short")

    with pytest.raises(ValidationError, match="at least 32") as error:
        Settings.from_env()

    assert "too-short" not in str(error.value)


def test_only_the_keys_need_the_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.delenv("SECRET_KEY")

    settings = Settings.from_env()

    with pytest.raises(MissingSecretKeyError, match="openssl rand"):
        InstanceKeys.from_settings(settings)


def test_the_secret_key_never_shows_in_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)

    settings = Settings.from_env()

    assert SECRET_KEY not in repr(settings)
    assert settings.instance_secret == SECRET_KEY.encode()


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        ("https://Teimerr.Example/", "https://teimerr.example"),
        ("https://teimerr.example:8443", "https://teimerr.example:8443"),
        ("http://localhost:8000", "http://localhost:8000"),
        ("http://127.0.0.1:8000/", "http://127.0.0.1:8000"),
    ],
)
def test_the_base_url_is_an_origin(
    monkeypatch: pytest.MonkeyPatch, base_url: str, expected: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("BASE_URL", base_url)

    assert Settings.from_env().base_url == expected


@pytest.mark.parametrize(
    "base_url",
    [
        "http://teimerr.example",
        "https://teimerr.example/app",
        "https://teimerr.example?x=1",
        "teimerr.example",
        "ftp://teimerr.example",
        "https://user:pass@teimerr.example",
        "https://teimerr.example:notaport",
    ],
)
def test_other_base_urls_are_refused(monkeypatch: pytest.MonkeyPatch, base_url: str) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("BASE_URL", base_url)

    with pytest.raises(ValidationError, match="base_url"):
        Settings.from_env()


def test_sign_up_is_invite_only_unless_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    assert Settings.from_env().signup_mode == "invite"

    monkeypatch.setenv("SIGNUP_MODE", "Open")
    assert Settings.from_env().signup_mode == "open"

    monkeypatch.setenv("SIGNUP_MODE", "closed")
    with pytest.raises(ValidationError, match="signup_mode"):
        Settings.from_env()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("127.0.0.1", "127.0.0.1"),
        (" 172.16.0.0/12 , 10.0.0.1 ", "172.16.0.0/12,10.0.0.1"),
        ("*", "*"),
        ("fd00::/8", "fd00::/8"),
    ],
)
def test_trusted_proxies_are_addresses_or_networks(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("TRUSTED_PROXIES", value)

    assert Settings.from_env().trusted_proxies == expected


def test_trusted_proxies_refuse_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("TRUSTED_PROXIES", "caddy")

    with pytest.raises(ValidationError, match="not an address"):
        Settings.from_env()
