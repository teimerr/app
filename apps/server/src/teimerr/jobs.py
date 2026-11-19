"""The job queue, on Procrastinate (decision 0023).

There are two kinds of job:

- **User jobs** do one user's work, such as a sync or a replan. A user job
  takes the user's ID and gets a `UserScope`, whose sessions see and change
  only that user's rows (0.3). Define one with `@user_job` next to the service
  it calls. Queue it with `job.defer(db, user_id)` in the transaction of the
  change that calls for it: the job exists only if that transaction commits.
- **System jobs** do cross-user work as teimerr_system. There are two kinds,
  the fan-out and housekeeping, all defined in `teimerr.worker` (test_jobs).

Two options keep jobs from colliding or piling up:

- `per_user_lock` (on the job): a user's jobs with the same lock never run at
  the same time, wherever they were queued.
- `coalesce` (when queueing): while the user's job is waiting, queueing it
  again does nothing, so a burst of requests leaves one job.

Procrastinate's periodic tasks have one fixed schedule each, so periodic
per-user work goes through the fan-out instead (`PeriodicKind`, `fan_out`).

Only this module imports Procrastinate (test_layering).
"""

from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, cast
from uuid import UUID

import procrastinate
import sentry_sdk
import structlog
from procrastinate.exceptions import AlreadyEnqueued, ConnectorException, UniqueViolation
from procrastinate.jobs import Status
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.database import (
    Database,
    driver_connection,
    queue_pool_settings,
    session_user,
)
from teimerr.settings import Settings

# Jobs share one event loop; each holds at most one database connection at a time.
WORKER_CONCURRENCY = 8
# A stopping worker waits this long for running jobs, then aborts them. Below
# the 10 s Docker waits before it kills a container.
SHUTDOWN_GRACE = timedelta(seconds=8)
# Jobs that succeed are deleted at once; failed, cancelled and aborted ones are
# kept this long for a look at what went wrong.
UNSUCCESSFUL_JOB_RETENTION = timedelta(days=7)

log = structlog.stdlib.get_logger(__name__)

# Never opened: queueing a job runs on the caller's session. The worker swaps
# in a connector with a pool of its own (`queue_open`).
queue = procrastinate.App(connector=procrastinate.PsycopgConnector())

_DATABASE = "database"


@dataclass(frozen=True, slots=True)
class UserScope:
    """What a user job gets: its user, and sessions that see only that user's rows.

    A job may open several short sessions, for example around a call to an
    outside API, instead of holding one transaction open during the call.
    """

    user_id: UUID
    _database: Database

    def session(self) -> AbstractAsyncContextManager[AsyncSession]:
        return self._database.user_session(self.user_id)


type UserJobFunction = Callable[[UserScope], Awaitable[None]]
type SystemJobFunction = Callable[[Database], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class UserJob:
    name: str
    per_user_lock: str | None
    _task: Any = field(repr=False)

    async def defer(self, db: AsyncSession, user_id: UUID, *, coalesce: bool = False) -> bool:
        """Queue the job in `db`'s transaction. It runs only once that commits.

        With `coalesce`, nothing is queued while this user's job is already
        waiting, and the result is False. A user's session queues jobs only
        for that user; a system session, for anyone.
        """
        scoped_to = session_user(db)
        if scoped_to is not None and scoped_to != user_id:
            raise ValueError("A user's session can queue jobs only for that user.")
        if not coalesce:
            await self._defer(db, user_id, queueing_lock=None)
            return True
        try:
            # The waiting job's queueing lock is a unique index, so a second
            # job fails to insert. A savepoint keeps that failure from
            # aborting the caller's transaction.
            async with db.begin_nested():
                await self._defer(db, user_id, queueing_lock=f"{self.name}:{user_id}")
        except AlreadyEnqueued:
            return False
        return True

    async def _defer(self, db: AsyncSession, user_id: UUID, *, queueing_lock: str | None) -> None:
        # Asking for the connection is what makes SQLAlchemy emit a pending SAVEPOINT.
        connection = await driver_connection(db)
        await self._task.configure(
            connection=connection,
            lock=None if self.per_user_lock is None else f"{user_id}:{self.per_user_lock}",
            queueing_lock=queueing_lock,
        ).defer_async(user_id=str(user_id))


@dataclass(frozen=True, slots=True)
class SystemJob:
    name: str
    cron: str
    module: str
    lock: str | None


_system_jobs: list[SystemJob] = []


def system_jobs() -> list[SystemJob]:
    return list(_system_jobs)


def user_job(
    name: str, *, per_user_lock: str | None = None
) -> Callable[[UserJobFunction], UserJob]:
    """Register a user job. `name` is stored with queued jobs, so keep it stable."""

    def register(run: UserJobFunction) -> UserJob:
        async def task(context: procrastinate.JobContext, *, user_id: str) -> None:
            scope = UserScope(UUID(user_id), _database(context))
            with structlog.contextvars.bound_contextvars(
                job=name, job_id=context.job.id, user_id=user_id
            ):
                await _reported(run(scope))

        registered = queue.task(name=name, pass_context=True)(task)
        return UserJob(name=name, per_user_lock=per_user_lock, _task=registered)

    return register


def system_job(name: str, *, cron: str) -> Callable[[SystemJobFunction], SystemJob]:
    """Register a system job that runs on a schedule.

    For `teimerr.worker` only: it is the one place cross-user jobs are defined.
    A system job must cope with a second run of itself overlapping it.
    """

    def register(run: SystemJobFunction) -> SystemJob:
        async def task(context: procrastinate.JobContext, *, timestamp: int) -> None:
            del timestamp  # when the run was due; the job looks at the clock itself
            with structlog.contextvars.bound_contextvars(job=name, job_id=context.job.id):
                await _reported(run(_database(context)))

        # The queueing lock keeps a backlog, say after the worker was down, from
        # stacking up runs. No lock: a run whose worker died would hold it until
        # retry_stalled_jobs put the run back, and that job's own stalled run
        # could never be put back.
        registered = queue.task(name=name, pass_context=True, queueing_lock=name)(task)
        # Procrastinate types periodic tasks as taking the timestamp positionally;
        # it passes it by keyword.
        queue.periodic(cron=cron)(cast(Any, registered))
        job = SystemJob(name=name, cron=cron, module=run.__module__, lock=registered.lock)
        _system_jobs.append(job)
        return job

    return register


def _database(context: procrastinate.JobContext) -> Database:
    # Procrastinate leaves the dict's types open; the worker puts the Database there.
    extra = cast(dict[str, object], context.additional_context)  # pyright: ignore[reportUnknownMemberType]
    database = extra.get(_DATABASE)
    if not isinstance(database, Database):
        raise TypeError("The worker passes the Database to jobs; run them with run_worker().")
    return database


async def _reported(work: Awaitable[None]) -> None:
    """Run a job's work; report an exception before Procrastinate marks the job failed."""
    try:
        await work
    except Exception as error:
        # IDs only, from the bound context; Procrastinate logs the traceback.
        log.error("job_failed", error=type(error).__name__)
        sentry_sdk.capture_exception(error)
        raise


# Periodic per-user work.

type DueQuery = Callable[[AsyncSession], Awaitable[Iterable[UUID]]]


@dataclass(frozen=True, slots=True)
class PeriodicKind:
    """A kind of periodic per-user work: who is due, and the job each of them gets.

    `due` runs as teimerr_system and reads only what it needs to decide. It
    decides from each user's own state, such as when their calendar last
    synced or a backoff they are in, not from the clock alone. So after the
    worker was down each user is caught up once, and after the first round
    users fall due at different times.
    """

    name: str
    due: DueQuery
    job: UserJob


@dataclass(frozen=True, slots=True)
class FanOutResult:
    queued: dict[str, int]
    coalesced: dict[str, int]
    failed: list[str]


async def fan_out(database: Database, kinds: Iterable[PeriodicKind]) -> FanOutResult:
    """Queue each kind's job for every user due for it, coalesced per user and kind.

    A backlog never stacks more than one waiting job per user and kind. Each
    kind runs on its own: one that fails is logged and reported, and the
    others go on.
    """
    result = FanOutResult(queued={}, coalesced={}, failed=[])
    for kind in kinds:
        try:
            async with database.system_session() as db:
                due = list(await kind.due(db))
            queued = 0
            for user_id in due:
                # A transaction per user: coalescing takes a savepoint, and
                # thousands in one transaction would slow down all of Postgres.
                async with database.system_session() as db:
                    if await kind.job.defer(db, user_id, coalesce=True):
                        queued += 1
        except Exception as error:
            log.exception("fan_out_failed", kind=kind.name)
            sentry_sdk.capture_exception(error)
            result.failed.append(kind.name)
            continue
        result.queued[kind.name] = queued
        result.coalesced[kind.name] = len(due) - queued
    if any(result.queued.values()) or result.failed:
        log.info(
            "fanned_out", queued=result.queued, coalesced=result.coalesced, failed=result.failed
        )
    return result


# The queue's own upkeep, for the housekeeping jobs. These run as teimerr_queue
# on the worker's pool, so only inside the worker.


@dataclass(frozen=True, slots=True)
class StalledJobs:
    retried: int
    failed: int


async def retry_stalled_jobs() -> StalledJobs:
    """Put back jobs whose worker died while running them.

    Such a job stays `doing` and would hold its per-user lock forever. One
    whose user already has the same job waiting is marked failed instead.
    """
    manager = queue.job_manager
    retried = failed = 0
    for job in await manager.get_stalled_jobs():
        if job.id is None:
            continue
        # A ConnectorException below means the job changed under us: an
        # overlapping run of this job got to it first.
        try:
            await manager.retry_job(job)
            retried += 1
            continue
        except UniqueViolation:
            pass
        except ConnectorException:
            continue
        try:
            await manager.finish_job_by_id_async(job.id, Status.FAILED, delete_job=False)
            failed += 1
        except ConnectorException:
            continue
    if retried or failed:
        log.warning("stalled_jobs_found", retried=retried, failed=failed)
    return StalledJobs(retried=retried, failed=failed)


async def delete_old_jobs() -> None:
    """Delete failed, cancelled and aborted jobs after a while; successful ones go at once."""
    await queue.job_manager.delete_old_jobs(
        nb_hours=int(UNSUCCESSFUL_JOB_RETENTION.total_seconds() // 3600),
        include_failed=True,
        include_cancelled=True,
        include_aborted=True,
    )


@asynccontextmanager
async def queue_open(settings: Settings) -> AsyncGenerator[None]:
    """The queue's own pool, as teimerr_queue: for running jobs and the queue's upkeep."""
    connector = procrastinate.PsycopgConnector(**queue_pool_settings(settings))
    with queue.replace_connector(connector):
        async with queue.open_async():
            yield


async def run_worker(
    settings: Settings, database: Database, *, until_idle: bool = False, signals: bool = True
) -> None:
    """Run jobs until SIGINT or SIGTERM, or with `until_idle`, until none is ready to run.

    Without `signals` the caller stops the worker by cancelling it.
    """
    async with queue_open(settings):
        await queue.run_worker_async(
            concurrency=WORKER_CONCURRENCY,
            wait=not until_idle,
            additional_context={_DATABASE: database},
            delete_jobs="successful",
            shutdown_graceful_timeout=SHUTDOWN_GRACE.total_seconds(),
            install_signal_handlers=signals,
        )
