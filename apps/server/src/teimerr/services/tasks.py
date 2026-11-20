"""Tasks, as far as Phase 0 needs them: a title, open or done.

Phase 1.1 makes this the full task domain. Every change tells the user's open
apps (`live_updates.notify_user`), in the same transaction.

Creating a task takes an optional ID from the app. An app that adds a task
while offline retries the request when it is back, maybe more than once, and
an ID it chose makes the retries create one task, not several.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.models import Task, TaskStatus
from teimerr.services import live_updates

TITLE_LENGTH = 500

log = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class TaskInfo:
    id: UUID
    title: str
    status: TaskStatus
    created_at: datetime
    updated_at: datetime


class TaskIdTakenError(Exception):
    """The ID the app chose belongs to a task that isn't this user's."""


def _info(task: Task) -> TaskInfo:
    return TaskInfo(
        id=task.id,
        title=task.title,
        status=task.status,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


async def list_tasks(db: AsyncSession) -> list[TaskInfo]:
    """The user's tasks, newest first."""
    rows = await db.scalars(select(Task).order_by(Task.created_at.desc(), Task.id.desc()))
    return [_info(row) for row in rows]


async def create_task(
    db: AsyncSession, user_id: UUID, *, title: str, task_id: UUID | None = None
) -> TaskInfo:
    """A new open task. With an ID that already names one of the user's tasks,
    that task, unchanged: the app is retrying.

    Raises TaskIdTakenError if the ID names someone else's task.
    """
    values: dict[str, object] = {"user_id": user_id, "title": title}
    if task_id is not None:
        values["id"] = task_id
    created = await db.scalar(
        insert(Task).values(values).on_conflict_do_nothing(index_elements=[Task.id]).returning(Task)
    )
    if created is None:
        # The ID is taken. Row-level security shows the task only if it is the user's.
        existing = await db.get(Task, task_id)
        if existing is None:
            raise TaskIdTakenError
        return _info(existing)
    await live_updates.notify_user(db, user_id, "task", created.id)
    log.info("task_created", task_id=created.id)
    return _info(created)


async def update_task(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
    *,
    title: str | None = None,
    status: TaskStatus | None = None,
) -> TaskInfo | None:
    """Change the title or the status. None if the user has no such task."""
    task = await db.get(Task, task_id, with_for_update=True)
    if task is None:
        return None
    changed = False
    if title is not None and title != task.title:
        task.title = title
        changed = True
    if status is not None and status != task.status:
        task.status = status
        changed = True
    if changed:
        await db.flush()
        await live_updates.notify_user(db, user_id, "task", task.id)
        log.info("task_updated", task_id=task.id, status=task.status)
    return _info(task)
