"""Setup codes and finishing setup. The setup screen arrives with the web app (Phase 0.7)."""

import uuid

import pytest
from sqlalchemy import select

from support import add_user, identity, make_settings
from teimerr.db.database import Database
from teimerr.db.models import LoginProvider, SetupPurpose, User, UserRole
from teimerr.services import setup
from teimerr.services.keys import InstanceKeys
from teimerr.services.login_providers import ProviderConfig

pytestmark = [pytest.mark.anyio, pytest.mark.db]

KEYS = InstanceKeys.from_settings(make_settings("postgresql://unused/db"))
CONFIG = ProviderConfig("google", "client-id", "client-secret")


async def _grant(
    database: Database, purpose: SetupPurpose, created_by: uuid.UUID | None = None
) -> setup.SetupGrant:
    async with database.system_session() as db:
        issued = await setup.issue(db, purpose, created_by=created_by)
        grant = await setup.check(db, issued.code)
    assert grant is not None
    return grant


async def _complete(
    database: Database, grant: setup.SetupGrant, sub: str
) -> setup.SetupResult | None:
    async with database.system_session() as db:
        return await setup.complete(db, KEYS, grant.code_id, CONFIG, identity(sub))


async def _users(database: Database) -> list[tuple[str, UserRole]]:
    async with database.system_session() as db:
        rows = await db.execute(select(User.email, User.role).order_by(User.id))
    return [(email, role) for email, role in rows]


async def test_the_first_person_to_finish_setup_is_the_admin(fresh_database: Database) -> None:
    result = await _complete(fresh_database, await _grant(fresh_database, "start"), "first")

    assert result is not None
    assert result.became_admin
    assert await _users(fresh_database) == [("first@example.com", "admin")]
    async with fresh_database.system_session() as db:
        provider = await db.scalar(select(LoginProvider))
    assert provider is not None
    assert KEYS.decrypt(provider.client_secret_ct, provider.key_version) == "client-secret"


async def test_a_code_works_once(fresh_database: Database) -> None:
    grant = await _grant(fresh_database, "cli")
    await _complete(fresh_database, grant, "first")

    assert await _complete(fresh_database, grant, "second") is None


async def test_a_start_code_stops_working_once_someone_has_signed_up(
    fresh_database: Database,
) -> None:
    async with fresh_database.system_session() as db:
        issued = await setup.issue(db, "start")
    await add_user(fresh_database, "someone")

    async with fresh_database.system_session() as db:
        assert await setup.check(db, issued.code) is None


async def test_a_code_from_the_cli_makes_whoever_finishes_an_admin(
    fresh_database: Database,
) -> None:
    await add_user(fresh_database, "member")

    await _complete(fresh_database, await _grant(fresh_database, "cli"), "member")
    await _complete(fresh_database, await _grant(fresh_database, "cli"), "newcomer")

    assert await _users(fresh_database) == [
        ("member@example.com", "admin"),
        ("newcomer@example.com", "admin"),
    ]


async def test_an_admin_code_changes_the_provider_but_no_accounts(
    fresh_database: Database,
) -> None:
    admin = await add_user(fresh_database, "admin", role="admin")

    result = await _complete(
        fresh_database, await _grant(fresh_database, "admin", created_by=admin), "stranger"
    )

    assert result is not None
    assert not result.became_admin
    assert await _users(fresh_database) == [("admin@example.com", "admin")]


def test_codes_are_readable_and_forgiving() -> None:
    code = setup.new_code()

    assert [len(group) for group in code.split("-")] == [5, 5, 5, 5]
    assert setup.normalize(f" {code.lower()} ") == code.replace("-", "")
    assert setup.normalize("oil-u") == "011V"
