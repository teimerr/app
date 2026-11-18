"""Rows written through a session are complete when the session ends.

Sessions close with their block and don't expire rows on commit, so a value
the server generates (a key, created_at, updated_at) must come back with the
write itself. Otherwise reading it afterwards raises.
"""

from uuid import UUID

import pytest
from sqlalchemy import inspect

from factories import ROW_FACTORIES
from teimerr.db.database import Database
from teimerr.db.models import Base, LoginProvider, Task

pytestmark = [pytest.mark.anyio, pytest.mark.db]


def test_every_model_loads_server_values_when_it_writes() -> None:
    lazy = [mapper.class_.__name__ for mapper in Base.registry.mappers if not mapper.eager_defaults]

    assert lazy == [], f"{lazy}: keep Base's eager_defaults, so written rows come back whole"


def test_nullable_columns_default_to_null() -> None:
    # A column left out of an INSERT isn't loaded afterwards; with a default,
    # the ORM writes NULL itself and knows the value.
    missing = [
        f"{table.name}.{column.name}"
        for table in Base.metadata.tables.values()
        for column in table.columns
        if column.nullable and column.default is None and column.server_default is None
    ]

    assert missing == [], f"Declare these with _nullable() in teimerr.db.models: {missing}"


@pytest.mark.parametrize("table", sorted(ROW_FACTORIES))
async def test_an_added_row_is_complete_after_the_session(
    database: Database, table: str, alice: UUID
) -> None:
    async with database.system_session() as session:
        rows = ROW_FACTORIES[table](alice)
        session.add_all(rows)

    row = rows[-1]
    unloaded = inspect(row).unloaded
    assert unloaded == set(), f"{table}: {sorted(unloaded)} weren't loaded when the row was written"


async def test_an_updated_row_is_complete_after_the_session(
    database: Database, alice: UUID
) -> None:
    async with database.user_session(alice) as session:
        task = Task(user_id=alice, title="Draft")
        session.add(task)
    async with database.user_session(alice) as session:
        task = await session.get_one(Task, task.id)
        task.title = "Final"

    assert task.updated_at > task.created_at


async def test_changing_a_login_provider_moves_updated_at(database: Database) -> None:
    async with database.system_session() as session:
        provider = LoginProvider(
            kind="oidc",
            issuer="https://id.example.com",
            client_id="a",
            client_secret_ct=b"ct",
            key_version=1,
        )
        session.add(provider)
    created = provider.updated_at
    async with database.system_session() as session:
        provider = await session.get_one(LoginProvider, provider.id)
        provider.key_version = 2

    assert provider.updated_at > created
    async with database.system_session() as session:
        await session.delete(provider)
