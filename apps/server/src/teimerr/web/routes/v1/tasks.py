"""The signed-in user's tasks: list, add, rename, complete and reopen."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from teimerr.db.models import TaskStatus
from teimerr.services import tasks
from teimerr.services.tasks import TaskInfo
from teimerr.web.auth import CallerDep
from teimerr.web.deps import DatabaseDep
from teimerr.web.errors import ApiError

router = APIRouter(prefix="/tasks", tags=["tasks"])

Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=tasks.TITLE_LENGTH),
]


class Task(BaseModel):
    id: UUID
    title: str
    status: TaskStatus
    created_at: datetime
    updated_at: datetime


class NewTask(BaseModel):
    id: UUID | None = Field(
        default=None,
        description=(
            "Chosen by the app, so that retrying after a lost answer adds the task once. "
            "Sending an ID that is already one of your tasks returns that task unchanged."
        ),
    )
    title: Title


class TaskChange(BaseModel):
    title: Title | None = None
    status: TaskStatus | None = Field(default=None, description="done completes; open reopens")


def _task(info: TaskInfo) -> Task:
    return Task(
        id=info.id,
        title=info.title,
        status=info.status,
        created_at=info.created_at,
        updated_at=info.updated_at,
    )


@router.get("")
async def list_tasks(caller: CallerDep, database: DatabaseDep) -> list[Task]:
    """Every task of the account, newest first."""
    async with database.user_session(caller.user_id) as db:
        found = await tasks.list_tasks(db)
    return [_task(info) for info in found]


@router.post("", status_code=201)
async def create_task(body: NewTask, caller: CallerDep, database: DatabaseDep) -> Task:
    """Add an open task."""
    async with database.user_session(caller.user_id) as db:
        try:
            created = await tasks.create_task(db, caller.user_id, title=body.title, task_id=body.id)
        except tasks.TaskIdTakenError as taken:
            raise ApiError(409, "That ID is taken. Choose a new one.") from taken
    return _task(created)


@router.patch("/{task_id}")
async def update_task(
    task_id: UUID, body: TaskChange, caller: CallerDep, database: DatabaseDep
) -> Task:
    """Rename a task, or complete or reopen it."""
    async with database.user_session(caller.user_id) as db:
        updated = await tasks.update_task(
            db, caller.user_id, task_id, title=body.title, status=body.status
        )
    if updated is None:
        raise ApiError(404, "No such task.")
    return _task(updated)
