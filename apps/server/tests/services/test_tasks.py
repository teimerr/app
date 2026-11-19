"""Tasks: every change tells the user's apps, and an ID the app chose makes retries safe."""

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest

from teimerr.db.database import Database
from teimerr.services import live_updates, tasks
from teimerr.services.live_updates import Changed, Message
from teimerr.settings import Settings

pytestmark = [pytest.mark.anyio, pytest.mark.db]


async def _next(messages: AsyncIterator[Message]) -> Message:
    async with asyncio.timeout(5):
        return await anext(messages)


async def test_adding_and_completing_a_task_tell_the_user_s_apps(
    settings: Settings, database: Database, alice: uuid.UUID
) -> None:
    async with live_updates.listen(settings) as messages:
        async with database.user_session(alice) as db:
            created = await tasks.create_task(db, alice, title="Water the plants")
        assert await _next(messages) == Changed(user_id=alice, resource="task", id=created.id)

        async with database.user_session(alice) as db:
            done = await tasks.update_task(db, alice, created.id, status="done")
        assert await _next(messages) == Changed(user_id=alice, resource="task", id=created.id)

    assert done is not None
    assert (done.status, done.updated_at > created.updated_at) == ("done", True)


async def test_a_change_that_changes_nothing_tells_nobody(
    settings: Settings, database: Database, alice: uuid.UUID
) -> None:
    async with database.user_session(alice) as db:
        created = await tasks.create_task(db, alice, title="Water the plants")

    async with live_updates.listen(settings) as messages:
        async with database.user_session(alice) as db:
            same = await tasks.update_task(db, alice, created.id, title="Water the plants")
            marker = uuid.uuid7()
            await live_updates.notify_user(db, alice, "session", marker)

        # The next message is the marker: the unchanged task announced nothing.
        assert await _next(messages) == Changed(user_id=alice, resource="session", id=marker)
    assert same == created


async def test_retrying_with_the_same_id_adds_one_task(
    database: Database, alice: uuid.UUID
) -> None:
    task_id = uuid.uuid7()

    async with database.user_session(alice) as db:
        first = await tasks.create_task(db, alice, title="Call Ada", task_id=task_id)
    async with database.user_session(alice) as db:
        again = await tasks.create_task(db, alice, title="Call Ada, edited", task_id=task_id)
        listed = await tasks.list_tasks(db)

    assert first.id == again.id == task_id
    assert again.title == "Call Ada"
    assert [task.id for task in listed].count(task_id) == 1


async def test_an_id_that_names_someone_else_s_task_is_refused(
    database: Database, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    async with database.user_session(alice) as db:
        alices = await tasks.create_task(db, alice, title="Alice's task")

    async with database.user_session(bob) as db:
        with pytest.raises(tasks.TaskIdTakenError):
            await tasks.create_task(db, bob, title="Bob's task", task_id=alices.id)
    async with database.user_session(alice) as db:
        listed = await tasks.list_tasks(db)

    assert [task.title for task in listed if task.id == alices.id] == ["Alice's task"]
