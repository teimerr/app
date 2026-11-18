"""One user can't read, change or delete another user's rows.

Every table with a user_id column gets the same checks through ROW_FACTORIES,
and test_every_user_table_has_a_row_factory makes a new table join them.
"""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4, uuid7

import psycopg
import pytest
from sqlalchemy import (
    ColumnElement,
    and_,
    delete,
    func,
    insert,
    inspect,
    literal,
    select,
    text,
    update,
)
from sqlalchemy.exc import DBAPIError, IntegrityError

from teimerr.db import APP_ROLE, Database
from teimerr.models import (
    AuthIdentity,
    Base,
    DeviceSession,
    Invite,
    LoginProvider,
    PushDevice,
    Task,
    User,
    UserSettings,
)

pytestmark = [pytest.mark.anyio, pytest.mark.db]


def _device_session(user_id: UUID) -> DeviceSession:
    return DeviceSession(
        id=uuid7(),
        user_id=user_id,
        client="ios",
        refresh_hash=uuid4().bytes,
        family_id=uuid7(),
        expires_at=datetime.now(UTC) + timedelta(days=30),
    )


def _expo_token() -> str:
    return f"ExponentPushToken[{uuid4().hex}]"


def _push_device(user_id: UUID) -> list[Base]:
    session = _device_session(user_id)
    device = PushDevice(
        user_id=user_id, session_id=session.id, platform="ios", expo_token=_expo_token()
    )
    return [session, device]


# The rows to add for one user; the last is a row of the table under test.
ROW_FACTORIES: dict[str, Callable[[UUID], list[Base]]] = {
    "user_settings": lambda user_id: [UserSettings(user_id=user_id)],
    "auth_identities": lambda user_id: [
        AuthIdentity(
            user_id=user_id,
            provider="google",
            issuer="https://accounts.google.com",
            subject=uuid4().hex,
        )
    ],
    "device_sessions": lambda user_id: [_device_session(user_id)],
    "push_devices": _push_device,
    "tasks": lambda user_id: [Task(user_id=user_id, title="Water the plants")],
}


@contextmanager
def _denied() -> Generator[None]:
    """Postgres refused: no privilege, or a row-level-security check failed."""
    with pytest.raises(DBAPIError) as raised:
        yield
    assert isinstance(raised.value.orig, psycopg.errors.InsufficientPrivilege), raised.value.orig


async def _new_user(database: Database, role: str = "member") -> UUID:
    async with database.system_session() as session:
        user = User(email=f"{uuid4().hex}@example.com", role=role)
        session.add(user)
        await session.flush()
        return user.id


async def _add_row(database: Database, table: str, user_id: UUID) -> ColumnElement[bool]:
    """Add a row for `user_id` as the system role; returns a filter matching only it."""
    async with database.system_session() as session:
        rows = ROW_FACTORIES[table](user_id)
        session.add_all(rows)
        await session.flush()
        identity = inspect(rows[-1]).identity
    assert identity is not None
    columns = Base.metadata.tables[table].primary_key.columns
    return and_(*(column == value for column, value in zip(columns, identity, strict=True)))


async def _visible(
    database: Database, user_id: UUID | None, table: str, where: ColumnElement[bool]
) -> int:
    """How many rows matching `where` the user (or, with None, the system role) sees."""
    scope = database.system_session() if user_id is None else database.user_session(user_id)
    async with scope as session:
        count = await session.scalar(
            select(func.count()).select_from(Base.metadata.tables[table]).where(where)
        )
    return count or 0


async def _app_may(
    database: Database, privilege: str, table: str, column: str | None = None
) -> bool:
    async with database.system_session() as session:
        if column is None:
            query = text("SELECT has_table_privilege(:role, :table, :privilege)")
        else:
            query = text("SELECT has_column_privilege(:role, :table, :column, :privilege)")
        allowed = await session.scalar(
            query, {"role": APP_ROLE, "table": table, "column": column, "privilege": privilege}
        )
    return bool(allowed)


async def _updatable_column(database: Database, table: str) -> str | None:
    for column in Base.metadata.tables[table].columns:
        if await _app_may(database, "UPDATE", table, column.name):
            return column.name
    return None


@pytest.fixture
async def alice(database: Database) -> UUID:
    return await _new_user(database)


@pytest.fixture
async def bob(database: Database) -> UUID:
    return await _new_user(database)


@pytest.fixture(params=sorted(ROW_FACTORIES))
def table(request: pytest.FixtureRequest) -> str:
    name: str = request.param
    return name


def test_every_user_table_has_a_row_factory(migrated_database_url: str) -> None:
    with psycopg.connect(migrated_database_url) as conn:
        rows = conn.execute(
            """
            SELECT c.relname FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
            WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
              AND a.attname = 'user_id'
            """
        ).fetchall()
    user_tables = {name for (name,) in rows}

    assert user_tables == set(ROW_FACTORIES), (
        f"Add a factory to ROW_FACTORIES for {sorted(user_tables - set(ROW_FACTORIES))}, "
        "so the cross-user tests cover it"
    )


async def test_the_owner_sees_their_row(database: Database, table: str, alice: UUID) -> None:
    row = await _add_row(database, table, alice)

    assert await _visible(database, alice, table, row) == 1


async def test_another_user_sees_nothing(
    database: Database, table: str, alice: UUID, bob: UUID
) -> None:
    row = await _add_row(database, table, alice)

    assert await _visible(database, bob, table, row) == 0
    async with database.user_session(bob) as session:
        everything = await session.scalar(
            select(func.count()).select_from(Base.metadata.tables[table])
        )
    assert everything == 0


async def test_another_user_cannot_change_it(
    database: Database, table: str, alice: UUID, bob: UUID
) -> None:
    row = await _add_row(database, table, alice)
    target = Base.metadata.tables[table]
    column = await _updatable_column(database, table)

    if column is None:
        with _denied():
            async with database.user_session(bob) as session:
                await session.execute(update(target).where(row).values(user_id=bob))
    else:
        async with database.user_session(bob) as session:
            changed = await session.execute(
                update(target).where(row).values({column: target.c[column]}).returning(literal(1))
            )
            assert changed.all() == []


async def test_another_user_cannot_delete_it(
    database: Database, table: str, alice: UUID, bob: UUID
) -> None:
    row = await _add_row(database, table, alice)
    target = Base.metadata.tables[table]

    if await _app_may(database, "DELETE", table):
        async with database.user_session(bob) as session:
            deleted = await session.execute(delete(target).where(row).returning(literal(1)))
            assert deleted.all() == []
    else:
        with _denied():
            async with database.user_session(bob) as session:
                await session.execute(delete(target).where(row))

    assert await _visible(database, None, table, row) == 1


async def test_another_user_cannot_add_rows_for_them(
    database: Database, table: str, alice: UUID, bob: UUID
) -> None:
    row = await _add_row(database, table, alice)
    target = Base.metadata.tables[table]
    async with database.system_session() as session:
        values = dict((await session.execute(select(target).where(row))).mappings().one())
    if "id" in values:
        values["id"] = uuid7()

    with _denied():
        async with database.user_session(bob) as session:
            await session.execute(insert(target).values(values))


async def test_the_owner_cannot_hand_it_to_another_user(
    database: Database, table: str, alice: UUID, bob: UUID
) -> None:
    row = await _add_row(database, table, alice)
    target = Base.metadata.tables[table]

    with _denied():
        async with database.user_session(alice) as session:
            await session.execute(update(target).where(row).values(user_id=bob))


async def test_deleting_the_account_deletes_it(database: Database, table: str, alice: UUID) -> None:
    row = await _add_row(database, table, alice)

    async with database.user_session(alice) as session:
        await session.execute(delete(User).where(User.id == alice))

    assert await _visible(database, None, table, row) == 0


async def test_a_user_sees_only_their_own_user_row(
    database: Database, alice: UUID, bob: UUID
) -> None:
    async with database.user_session(alice) as session:
        visible = (await session.scalars(select(User.id))).all()
        renamed = await session.execute(
            update(User).where(User.id == bob).values(display_name="Mallory").returning(User.id)
        )
        assert renamed.all() == []

    assert visible == [alice]


async def test_a_user_can_rename_themselves_but_not_change_role_or_email(
    database: Database, alice: UUID
) -> None:
    async with database.user_session(alice) as session:
        await session.execute(update(User).where(User.id == alice).values(display_name="Alice"))

    for change in ({"role": "admin"}, {"email": "someone@example.com"}):
        with _denied():
            async with database.user_session(alice) as session:
                await session.execute(update(User).where(User.id == alice).values(change))

    async with database.system_session() as session:
        user = await session.get_one(User, alice)
    assert (user.display_name, user.role) == ("Alice", "member")


async def test_a_user_cannot_create_users(database: Database, alice: UUID) -> None:
    with _denied():
        async with database.user_session(alice) as session:
            await session.execute(insert(User).values(email="new@example.com"))


async def test_login_providers_are_for_the_system_role_only(
    database: Database, alice: UUID
) -> None:
    async with database.system_session() as session:
        await session.execute(delete(LoginProvider))
        session.add(
            LoginProvider(kind="google", client_id="id", client_secret_ct=b"ct", key_version=1)
        )

    with _denied():
        async with database.user_session(alice) as session:
            await session.execute(select(LoginProvider))
    async with database.system_session() as session:
        assert (await session.scalars(select(LoginProvider.kind))).all() == ["google"]


def _invite(created_by: UUID) -> Invite:
    return Invite(
        created_by=created_by,
        code_hash=uuid4().bytes,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )


async def test_members_cannot_see_or_create_invites(database: Database, bob: UUID) -> None:
    admin = await _new_user(database, role="admin")
    async with database.user_session(admin) as session:
        session.add(_invite(admin))

    async with database.user_session(bob) as session:
        assert (await session.scalars(select(Invite))).all() == []
    with _denied():
        async with database.user_session(bob) as session:
            session.add(_invite(bob))


async def test_admins_share_invites_but_create_only_their_own(database: Database) -> None:
    first, second = await _new_user(database, "admin"), await _new_user(database, "admin")
    async with database.user_session(first) as session:
        invite = _invite(first)
        session.add(invite)

    async with database.user_session(second) as session:
        assert invite.id in (await session.scalars(select(Invite.id))).all()
    with _denied():
        async with database.user_session(second) as session:
            session.add(_invite(first))
    async with database.user_session(second) as session:
        revoked = await session.execute(
            delete(Invite).where(Invite.id == invite.id).returning(Invite.id)
        )
        assert revoked.all() == [(invite.id,)]


async def test_a_row_cannot_point_at_another_users_row(
    database: Database, alice: UUID, bob: UUID
) -> None:
    alices_session = _device_session(alice)
    async with database.system_session() as session:
        session.add(alices_session)

    # Even the system role can't: the key includes user_id.
    with pytest.raises(IntegrityError):
        async with database.system_session() as session:
            session.add(
                PushDevice(
                    user_id=bob,
                    session_id=alices_session.id,
                    platform="ios",
                    expo_token=_expo_token(),
                )
            )
