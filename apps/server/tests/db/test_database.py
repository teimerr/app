"""The database the server is built for: Postgres 18 with pgvector.

These run against a real server (compose.yaml locally, a service container in
CI). A connection failure is a test failure, never a skip.
"""

import asyncio
import contextlib
import gc

import anyio
import pytest
from psycopg.conninfo import make_conninfo
from sqlalchemy.engine import make_url

from support import make_settings
from teimerr.db.database import (
    AsyncConnection,
    Database,
    connect_listener,
    create_db_engine,
    driver_connection,
    queue_pool_settings,
)

pytestmark = pytest.mark.db


@pytest.mark.anyio
async def test_server_is_postgres_18_or_newer(database_url: str) -> None:
    async with await AsyncConnection.connect(database_url) as conn:
        assert conn.info.server_version >= 180000


@pytest.mark.anyio
async def test_pgvector_and_uuidv7_are_available(database_url: str) -> None:
    async with (
        await AsyncConnection.connect(database_url) as conn,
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


class _Relay:
    """A TCP relay to Postgres that says when a client connects and when it hangs up."""

    def __init__(self, target_host: str, target_port: int) -> None:
        self.target = (target_host, target_port)
        self.connected = asyncio.Event()
        self.hung_up = asyncio.Event()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connected.set()
        upstream_reader, upstream_writer = await asyncio.open_connection(*self.target)
        to_client = asyncio.create_task(_pipe(upstream_reader, writer))
        await _pipe(reader, upstream_writer)  # until the client closes its socket
        self.hung_up.set()
        to_client.cancel()
        upstream_writer.close()
        writer.close()


async def _pipe(source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
    with contextlib.suppress(ConnectionError):
        while data := await source.read(65536):
            sink.write(data)
            await sink.drain()


@pytest.mark.anyio
async def test_a_connect_cancelled_during_its_handshake_closes_its_socket(
    database_url: str,
) -> None:
    """psycopg leaves such a socket open until the cycle collector runs, and
    Postgres holds its backend in `starting` for a minute meanwhile.

    The cycle forms when an earlier address failed: psycopg keeps that
    attempt's error, whose traceback holds the frame that holds the current
    attempt. As with `localhost` where only 127.0.0.1 listens (Docker's
    published port): ::1 is refused first. Here, port 1 is.
    """
    target = make_url(database_url)
    relay = _Relay(target.host or "localhost", target.port or 5432)
    server = await asyncio.start_server(relay.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    via_relay = make_conninfo(
        target.set(drivername="postgresql").render_as_string(hide_password=False),
        host="127.0.0.1,127.0.0.1",
        port=f"1,{port}",
    )
    # Only closing the connection can free the socket now, as at a test's teardown.
    gc.disable()
    try:
        attempt = asyncio.create_task(AsyncConnection.connect(via_relay))
        await relay.connected.wait()
        attempt.cancel()
        with pytest.raises(asyncio.CancelledError):
            await attempt

        async with asyncio.timeout(5):
            await relay.hung_up.wait()
    finally:
        gc.enable()
        # A socket the client left open would keep wait_closed waiting.
        server.close()
        server.close_clients()
        await server.wait_closed()


def test_every_connection_the_server_opens_closes_a_cancelled_connect(
    migrated_database_url: str,
) -> None:
    settings = make_settings(migrated_database_url)

    async def driver_of_the_engine() -> object:
        database = Database(create_db_engine(settings))
        try:
            async with database.system_session() as db:
                return await driver_connection(db)
        finally:
            await database.dispose()

    async def listener() -> object:
        connection = await connect_listener(settings)
        await connection.close()
        return connection

    assert isinstance(anyio.run(driver_of_the_engine), AsyncConnection)
    assert isinstance(anyio.run(listener), AsyncConnection)
    assert queue_pool_settings(settings)["connection_class"] is AsyncConnection
