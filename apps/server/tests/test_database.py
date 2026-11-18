"""The database the server is built for: Postgres 18 with pgvector.

These run against a real server (compose.yaml locally, a service container in
CI). A connection failure is a test failure, never a skip.
"""

import psycopg
import pytest

pytestmark = [pytest.mark.anyio, pytest.mark.db]


async def test_server_is_postgres_18_or_newer(database_url: str) -> None:
    async with await psycopg.AsyncConnection.connect(database_url) as conn:
        assert conn.info.server_version >= 180000


async def test_pgvector_and_uuidv7_are_available(database_url: str) -> None:
    async with (
        await psycopg.AsyncConnection.connect(database_url) as conn,
        conn.transaction(force_rollback=True),
    ):
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        distance = await (
            await conn.execute("SELECT '[1,0]'::vector <-> '[0,0]'::vector")
        ).fetchone()
        new_id = await (await conn.execute("SELECT uuidv7()")).fetchone()

    assert distance == (1.0,)
    assert new_id is not None
    assert new_id[0].version == 7
