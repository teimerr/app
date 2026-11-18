"""Sessions carry their scope; nothing else does.

A connection outside Database.user_session() and Database.system_session()
acts as teimerr_app with no user, and a session's role and user end with its
transaction, so a pooled connection never hands them to the next user.
"""

import re
from collections.abc import AsyncGenerator
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from sqlalchemy import func, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

import teimerr
from support import make_settings
from teimerr.db.database import APP_ROLE, SYSTEM_ROLE, Database, create_db_engine
from teimerr.db.models import Task, User

pytestmark = [pytest.mark.anyio, pytest.mark.db]

SOURCE = Path(teimerr.__file__).parent
# Only these may switch roles or set app.user_id.
SCOPE_OWNERS = {SOURCE / "db" / "database.py", SOURCE / "db" / "migrations"}
# Matched across line breaks, so a statement split over lines is caught too. A
# tripwire for mistakes, not a security boundary (decision 0017).
_SCOPE_SQL = re.compile(
    r"\b(set\s+(local\s+|session\s+)?role|reset\s+(role|all)|role\s+none"
    r"|session\s+authorization|discard\s+all|set_config)\b|app\.user_id",
    re.IGNORECASE,
)

_WHO = text("SELECT current_user, coalesce(current_setting('app.user_id', true), '')")


@pytest.fixture
async def one_connection(migrated_database_url: str) -> AsyncGenerator[Database]:
    """A database whose pool holds a single connection, so every session reuses it."""
    database = Database(
        create_db_engine(make_settings(migrated_database_url), pool_size=1, max_overflow=0)
    )
    try:
        yield database
    finally:
        await database.dispose()


async def _user_with_a_task(database: Database) -> UUID:
    async with database.system_session() as session:
        user = User(email=f"{uuid4().hex}@example.com")
        session.add(user)
        await session.flush()
        session.add(Task(user_id=user.id, title="Call the dentist"))
        return user.id


async def _who(database: Database) -> tuple[str, str]:
    async with database.engine.connect() as connection:
        user, user_id = (await connection.execute(_WHO)).one()
    return user, user_id


async def test_a_connection_outside_a_session_sees_no_rows_and_writes_none(
    database: Database,
) -> None:
    owner = await _user_with_a_task(database)

    async with database.engine.connect() as connection:
        assert (await connection.execute(_WHO)).one() == (APP_ROLE, "")
        assert await connection.scalar(select(func.count()).select_from(Task)) == 0
        with pytest.raises(DBAPIError) as raised:
            await connection.execute(insert(Task).values(user_id=owner, title="Sneaky"))
    assert isinstance(raised.value.orig, psycopg.errors.InsufficientPrivilege)


async def test_the_user_scope_ends_with_the_transaction(one_connection: Database) -> None:
    owner = await _user_with_a_task(one_connection)

    async with one_connection.user_session(owner) as session:
        assert (await session.execute(_WHO)).one() == (APP_ROLE, str(owner))
        assert await session.scalar(select(func.count()).select_from(Task)) == 1

    assert await _who(one_connection) == (APP_ROLE, "")


async def test_the_system_scope_ends_with_the_transaction(one_connection: Database) -> None:
    async with one_connection.system_session() as session:
        assert (await session.execute(_WHO)).one() == (SYSTEM_ROLE, "")

    assert await _who(one_connection) == (APP_ROLE, "")


async def test_a_failed_session_rolls_back_and_leaves_no_scope(one_connection: Database) -> None:
    owner = await _user_with_a_task(one_connection)

    async def fail_after_a_write() -> None:
        async with one_connection.user_session(owner) as session:
            session.add(Task(user_id=owner, title="Never saved"))
            await session.flush()
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        await fail_after_a_write()

    assert await _who(one_connection) == (APP_ROLE, "")
    async with one_connection.user_session(owner) as session:
        assert await session.scalar(select(func.count()).select_from(Task)) == 1


async def test_a_commit_inside_the_block_keeps_the_scope(one_connection: Database) -> None:
    owner = await _user_with_a_task(one_connection)

    async with one_connection.user_session(owner) as session:
        session.add(Task(user_id=owner, title="Second"))
        await session.commit()
        assert (await session.execute(_WHO)).one() == (APP_ROLE, str(owner))
        assert await session.scalar(select(func.count()).select_from(Task)) == 2


def test_only_teimerr_db_switches_roles_or_sets_the_user() -> None:
    offenders = [
        f"{path.relative_to(SOURCE)}:{source.count(chr(10), 0, match.start()) + 1}: {match[0]}"
        for path in sorted(SOURCE.rglob("*.py"))
        if not any(path == owner or owner in path.parents for owner in SCOPE_OWNERS)
        for source in [path.read_text()]
        for match in _SCOPE_SQL.finditer(source)
    ]

    assert offenders == [], (
        "Open sessions with Database.user_session() or Database.system_session() "
        "instead of switching roles or setting app.user_id yourself:\n" + "\n".join(offenders)
    )


async def test_pgoptions_and_extra_connect_args_are_kept(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PGOPTIONS", "-c statement_timeout=1234")
    database = Database(
        create_db_engine(
            make_settings(migrated_database_url), connect_args={"application_name": "probe"}
        )
    )
    try:
        async with database.engine.connect() as connection:
            row = await connection.execute(
                text(
                    "SELECT current_user, current_setting('statement_timeout'), "
                    "current_setting('application_name')"
                )
            )
            assert row.one() == (APP_ROLE, "1234ms", "probe")
    finally:
        await database.dispose()


async def test_options_in_the_url_win_over_pgoptions(
    migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PGOPTIONS", "-c statement_timeout=1234")
    url = make_url(migrated_database_url).update_query_dict(
        {"options": "-c statement_timeout=4321 -c role=teimerr_system"}
    )
    database = Database(create_db_engine(make_settings(url.render_as_string(hide_password=False))))
    try:
        async with database.engine.connect() as connection:
            row = await connection.execute(
                text("SELECT current_user, current_setting('statement_timeout')")
            )
            # The URL can't change the starting role: ours is applied last.
            assert row.one() == (APP_ROLE, "4321ms")
    finally:
        await database.dispose()
