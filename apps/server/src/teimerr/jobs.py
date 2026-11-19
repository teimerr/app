"""The job queue, on Procrastinate (decision 0023).

There are two kinds of job:

- **User jobs** do one user's work, such as a sync or a replan. A user job
  takes the user's ID and gets a `UserScope`, whose sessions see and change
  only that user's rows (0.3). Define one with `@user_job` next to the service
  it calls. Queue it with `job.defer(db, user_id)` in the transaction of the
  change that calls for it: the job exists only if that transaction commits.
  A job that needs more than the user takes `args`, a Pydantic model of IDs:
  Procrastinate logs a job's arguments, so they hold no content or secrets.
- **System jobs** do cross-user work as teimerr_system. There are two kinds,
  the fan-out and housekeeping, all defined in `teimerr.worker` (test_jobs).

Options when defining or queueing a user job:

- `per_user_lock` (on the job): a user's jobs with the same lock never run at
  the same time, wherever they were queued.
- `coalesce` (when queueing): while the user's job is waiting, queueing it
  again does nothing, so a burst of requests leaves one job.
- `delay` (when queueing): the job runs this long after `defer`, or later,
  by the database's clock, which also decides when a job is due.
- `retry` (on the job): a job that raised one of the listed exceptions runs
  again after a growing wait, such as after an outside service was down.

Procrastinate's periodic tasks have one fixed schedule each, so periodic
per-user work goes through the fan-out instead (`PeriodicKind`, `fan_out`).

Only this module imports Procrastinate (test_layering).
"""

from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, cast, overload
from uuid import UUID

import httpx2
import procrastinate
import sentry_sdk
import structlog
from procrastinate.exceptions import AlreadyEnqueued, ConnectorException, UniqueViolation
from procrastinate.jobs import Status
from pydantic import BaseModel
from sqlalchemy import DateTime, func, select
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
# Calls to outside services, such as Expo's push API, give up after this long.
HTTP_TIMEOUT = timedelta(seconds=10)

log = structlog.stdlib.get_logger(__name__)

# Never opened: queueing a job runs on the caller's session. The worker swaps
# in a connector with a pool of its own (`queue_open`).
queue = procrastinate.App(connector=procrastinate.PsycopgConnector())

_DATABASE = "database"
_HTTP = "http"


@dataclass(frozen=True, slots=True)
class UserScope:
    """What a user job gets: its user, sessions that see only that user's rows,
    and the worker's HTTP client for outside services.

    A job may open several short sessions, for example around a call to an
    outside API, instead of holding one transaction open during the call.
    """

    user_id: UUID
    _database: Database
    http: httpx2.AsyncClient

    def session(self) -> AbstractAsyncContextManager[AsyncSession]:
        return self._database.user_session(self.user_id)


type UserJobFunction = Callable[[UserScope], Awaitable[None]]
type SystemJobFunction = Callable[[Database], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class Retry:
    """Run a job again after it raised one of `on`, at most `retries` more times.

    The waits grow: `backoff` seconds, then its square, its cube, and so on.
    A retry is a new job with the same arguments, queued after the wait and
    coalesced if the failed one was: if the user's job is waiting already,
    that one does the work. (Procrastinate's own retry puts the failed job
    back in the queue, which a waiting coalesced copy refuses, leaving the
    failed job `doing` for as long as its worker runs.) A failure that will be
    retried is logged as `job_retrying`; only the last one is reported.
    """

    on: tuple[type[Exception], ...]
    retries: int
    backoff: int

    def wait_after(self, error: Exception, attempt: int) -> timedelta | None:
        """The wait before running again after `error` on run `attempt` (the
        first is 0), or None if the job doesn't run again."""
        if not isinstance(error, self.on) or attempt >= self.retries:
            return None
        return timedelta(seconds=self.backoff ** (attempt + 1))


@dataclass(frozen=True, slots=True)
class UserJob:
    """A user job that takes only the user."""

    name: str
    per_user_lock: str | None
    _task: Any = field(repr=False)

    async def defer(
        self,
        db: AsyncSession,
        user_id: UUID,
        *,
        coalesce: bool = False,
        delay: timedelta | None = None,
    ) -> bool:
        """Queue the job in `db`'s transaction. It runs only once that commits.

        With `coalesce`, nothing is queued while this user's job is already
        waiting, and the result is False. A user's session queues jobs only
        for that user; a system session, for anyone.
        """
        return await _defer(
            self._task,
            self.name,
            self.per_user_lock,
            db,
            user_id,
            args={},
            coalesce=coalesce,
            delay=delay,
        )


@dataclass(frozen=True, slots=True)
class UserJobWithArgs[A: BaseModel]:
    """A user job that takes the user and `A`, a model of IDs.

    It doesn't coalesce: a waiting job with other arguments would swallow this one.
    """

    name: str
    per_user_lock: str | None
    _task: Any = field(repr=False)

    async def defer(
        self, db: AsyncSession, user_id: UUID, args: A, *, delay: timedelta | None = None
    ) -> None:
        """Queue the job in `db`'s transaction. It runs only once that commits."""
        await _defer(
            self._task,
            self.name,
            self.per_user_lock,
            db,
            user_id,
            args={"args": args.model_dump(mode="json")},
            coalesce=False,
            delay=delay,
        )


async def _defer(
    task: Any,
    name: str,
    per_user_lock: str | None,
    db: AsyncSession,
    user_id: UUID,
    *,
    args: dict[str, Any],
    coalesce: bool,
    delay: timedelta | None,
) -> bool:
    scoped_to = session_user(db)
    if scoped_to is not None and scoped_to != user_id:
        raise ValueError("A user's session can queue jobs only for that user.")
    # Procrastinate's schedule_in counts from this process's clock; the
    # worker compares with the database's.
    run_at = (
        None
        if delay is None
        else await db.scalar(select(func.clock_timestamp(type_=DateTime(timezone=True)) + delay))
    )

    async def insert(queueing_lock: str | None) -> None:
        # Asking for the connection is what makes SQLAlchemy emit a pending SAVEPOINT.
        connection = await driver_connection(db)
        await task.configure(
            connection=connection,
            lock=None if per_user_lock is None else f"{user_id}:{per_user_lock}",
            queueing_lock=queueing_lock,
            schedule_at=run_at,
        ).defer_async(user_id=str(user_id), **args)

    if not coalesce:
        await insert(None)
        return True
    try:
        # The waiting job's queueing lock is a unique index, so a second
        # job fails to insert. A savepoint keeps that failure from
        # aborting the caller's transaction.
        async with db.begin_nested():
            await insert(f"{name}:{user_id}")
    except AlreadyEnqueued:
        return False
    return True


@dataclass(frozen=True, slots=True)
class SystemJob:
    name: str
    cron: str
    module: str
    lock: str | None


_system_jobs: list[SystemJob] = []


def system_jobs() -> list[SystemJob]:
    return list(_system_jobs)


@overload
def user_job(
    name: str, *, per_user_lock: str | None = None, retry: Retry | None = None
) -> Callable[[UserJobFunction], UserJob]: ...


@overload
def user_job[A: BaseModel](
    name: str, *, args: type[A], per_user_lock: str | None = None, retry: Retry | None = None
) -> Callable[[Callable[[UserScope, A], Awaitable[None]]], UserJobWithArgs[A]]: ...


def user_job(
    name: str,
    *,
    args: type[BaseModel] | None = None,
    per_user_lock: str | None = None,
    retry: Retry | None = None,
) -> Callable[[Callable[..., Awaitable[None]]], UserJob | UserJobWithArgs[Any]]:
    """Register a user job. `name` is stored with queued jobs, so keep it stable.

    With `args`, the job also takes an instance of that model, which `defer`
    stores as JSON and the worker validates again before the job runs.
    """
    model = args

    def register(run: Callable[..., Awaitable[None]]) -> UserJob | UserJobWithArgs[Any]:
        async def work(scope: UserScope, stored: object) -> None:
            if model is None:
                await run(scope)
            else:
                await run(scope, model.model_validate(stored))

        # `args` is the name the arguments are stored under in the job's row;
        # `attempt` counts the retries before this run.
        async def task(
            context: procrastinate.JobContext,
            *,
            user_id: str,
            args: object = None,
            attempt: int = 0,
        ) -> None:
            database = _database(context)
            scope = UserScope(UUID(user_id), database, _http(context))
            with structlog.contextvars.bound_contextvars(
                job=name, job_id=context.job.id, user_id=user_id
            ):
                try:
                    await work(scope, args)
                except Exception as error:
                    wait = None if retry is None else retry.wait_after(error, attempt)
                    if wait is None:
                        _report(error)
                        raise
                    try:
                        async with database.user_session(scope.user_id) as db:
                            await _defer(
                                registered,
                                name,
                                per_user_lock,
                                db,
                                scope.user_id,
                                args=({} if args is None else {"args": args})
                                | {"attempt": attempt + 1},
                                coalesce=context.job.queueing_lock is not None,
                                delay=wait,
                            )
                    except Exception as queueing_error:
                        _report(queueing_error)
                        raise
                    log.warning("job_retrying", error=type(error).__name__, attempt=attempt + 1)

        registered = queue.task(name=name, pass_context=True)(task)
        if model is None:
            return UserJob(name=name, per_user_lock=per_user_lock, _task=registered)
        return UserJobWithArgs[Any](name=name, per_user_lock=per_user_lock, _task=registered)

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


def _extra(context: procrastinate.JobContext) -> dict[str, object]:
    # Procrastinate leaves the dict's types open; the worker fills it in run_worker().
    return cast(dict[str, object], context.additional_context)  # pyright: ignore[reportUnknownMemberType]


def _database(context: procrastinate.JobContext) -> Database:
    database = _extra(context).get(_DATABASE)
    if not isinstance(database, Database):
        raise TypeError("The worker passes the Database to jobs; run them with run_worker().")
    return database


def _http(context: procrastinate.JobContext) -> httpx2.AsyncClient:
    http = _extra(context).get(_HTTP)
    if not isinstance(http, httpx2.AsyncClient):
        raise TypeError("The worker passes its HTTP client to jobs; run them with run_worker().")
    return http


async def _reported(work: Awaitable[None]) -> None:
    """Run a job's work; report an exception before Procrastinate marks the job failed."""
    try:
        await work
    except Exception as error:
        _report(error)
        raise


def _report(error: Exception) -> None:
    # IDs only, from the bound context; Procrastinate logs the traceback.
    log.error("job_failed", error=type(error).__name__)
    sentry_sdk.capture_exception(error)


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
    settings: Settings,
    database: Database,
    *,
    until_idle: bool = False,
    signals: bool = True,
    http_transport: httpx2.AsyncBaseTransport | None = None,
) -> None:
    """Run jobs until SIGINT or SIGTERM, or with `until_idle`, until none is ready to run.

    Without `signals` the caller stops the worker by cancelling it.
    `http_transport` replaces the network for jobs' calls to outside services;
    tests pass a fake service.
    """
    async with (
        queue_open(settings),
        httpx2.AsyncClient(transport=http_transport, timeout=HTTP_TIMEOUT.total_seconds()) as http,
    ):
        await queue.run_worker_async(
            concurrency=WORKER_CONCURRENCY,
            wait=not until_idle,
            additional_context={_DATABASE: database, _HTTP: http},
            delete_jobs="successful",
            shutdown_graceful_timeout=SHUTDOWN_GRACE.total_seconds(),
            install_signal_handlers=signals,
        )
