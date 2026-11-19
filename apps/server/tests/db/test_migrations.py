"""Migrations: they run, undo, match the models, and work without a superuser."""

from collections.abc import Generator
from uuid import uuid4

import anyio
import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from psycopg import sql
from sqlalchemy import Connection, delete, func, select
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from support import create_database, drop_database, make_settings
from teimerr.db.database import APP_ROLE, QUEUE_ROLE, SYSTEM_ROLE, Database, create_db_engine
from teimerr.db.migrate import alembic_config, downgrade, upgrade
from teimerr.db.models import Base, Task, User

pytestmark = pytest.mark.db


@pytest.fixture
def empty_database(database_url: str) -> Generator[str]:
    url = create_database(database_url)
    try:
        yield url
    finally:
        drop_database(database_url, url)


def _tables(url: str) -> list[str]:
    with psycopg.connect(url) as conn:
        rows = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        ).fetchall()
    return [name for (name,) in rows]


def test_every_revision_upgrades_downgrades_and_upgrades_again(empty_database: str) -> None:
    url = _url(empty_database)
    script = ScriptDirectory.from_config(alembic_config(url))
    revisions = [revision.revision for revision in reversed(list(script.walk_revisions()))]

    for revision in revisions:
        upgrade(url, revision)
        downgrade(url, "-1")
        upgrade(url, revision)
    upgrade(url)  # already at head: changes nothing

    assert set(_tables(empty_database)) == {*Base.metadata.tables, "alembic_version"}


def test_downgrading_everything_leaves_an_empty_schema(empty_database: str) -> None:
    url = _url(empty_database)
    upgrade(url)
    downgrade(url, "base")

    assert _tables(empty_database) == ["alembic_version"]


@pytest.mark.anyio
async def test_the_models_match_the_migrations(migrated_database_url: str) -> None:
    engine = create_async_engine(_url(migrated_database_url), poolclass=NullPool)

    def differences(connection: Connection) -> list[object]:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        return list(compare_metadata(context, Base.metadata))

    try:
        async with engine.connect() as connection:
            diff = await connection.run_sync(differences)
    finally:
        await engine.dispose()

    assert diff == [], "teimerr.db.models and the migrations disagree; change both"


@pytest.fixture
def login_without_superuser(
    database_url: str, migrated_database_url: str
) -> Generator[tuple[str, str]]:
    """A login like a managed Postgres admin's: owns its database, isn't a superuser.

    Returns (login URL for the new database, server URL as superuser). The
    roles already exist: the test run's own database created them.
    """
    del migrated_database_url
    name = f"teimerr_test_owner_{uuid4().hex[:12]}"
    password = uuid4().hex
    url = create_database(database_url)
    database = make_url(url).database
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(name), sql.Literal(password)
            )
        )
        conn.execute(
            sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                sql.Identifier(str(database)), sql.Identifier(name)
            )
        )
    # Managed providers install extensions for their admins; so does the superuser here.
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION vector")
    login = make_url(url).set(username=name, password=password)
    try:
        yield login.render_as_string(hide_password=False), database_url
    finally:
        drop_database(database_url, url)
        with psycopg.connect(database_url, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))


def test_a_login_that_cannot_use_the_roles_is_told_how_to_fix_it(
    login_without_superuser: tuple[str, str],
) -> None:
    login, _ = login_without_superuser
    name = make_url(login).username
    # Someone else created the roles, so this login can't grant them to itself.

    with pytest.raises(DBAPIError) as raised:
        upgrade(_url(login))

    error = raised.value.orig
    assert isinstance(error, psycopg.errors.RaiseException)
    assert error.diag.message_primary == f"The login {name} can't switch to the role teimerr_app."
    assert error.diag.message_hint == (
        f"As a superuser, run: GRANT teimerr_app TO {name} WITH INHERIT FALSE, SET TRUE"
    )


@pytest.mark.anyio
async def test_a_login_that_is_not_a_superuser_can_migrate_and_run(
    login_without_superuser: tuple[str, str],
) -> None:
    login, server = login_without_superuser
    name = make_url(login).username
    with psycopg.connect(server, autocommit=True) as conn:
        for role in (APP_ROLE, SYSTEM_ROLE, QUEUE_ROLE):
            conn.execute(
                sql.SQL("GRANT {} TO {} WITH INHERIT FALSE, SET TRUE").format(
                    sql.Identifier(role), sql.Identifier(str(name))
                )
            )

    # Alembic runs its own event loop, so not on this test's.
    await anyio.to_thread.run_sync(upgrade, _url(login))

    # Row-level security is forced on the owner too, so this checks that
    # cascades and the scoped sessions work when the owner isn't a superuser.
    database = Database(create_db_engine(make_settings(login)))
    try:
        async with database.system_session() as session:
            user = User(email="owner@example.com")
            session.add(user)
            await session.flush()
        async with database.user_session(user.id) as session:
            session.add(Task(user_id=user.id, title="Pack"))
        async with database.user_session(user.id) as session:
            await session.execute(delete(User).where(User.id == user.id))
        async with database.system_session() as session:
            assert await session.scalar(select(func.count()).select_from(Task)) == 0
    finally:
        await database.dispose()


def _url(url: str) -> URL:
    return make_settings(url).sqlalchemy_url
