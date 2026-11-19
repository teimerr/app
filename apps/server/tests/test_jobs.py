"""The job queue: user jobs, locks, coalescing, the fan-out and the queue's upkeep.

Jobs run on a real worker against a database of each test's own, so the jobs
of one test never meet another's.
"""

import asyncio
from collections import defaultdict
from collections.abc import AsyncGenerator, Iterable
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from factories import new_user
from support import (
    LogCapture,
    eventually,
    make_due,
    make_settings,
    queued_jobs,
    run_until_idle,
    running_worker,
    stall,
)
from teimerr import jobs
from teimerr.db.database import Database
from teimerr.db.models import Task, User
from teimerr.jobs import PeriodicKind, Retry, StalledJobs, UserScope, user_job
from teimerr.settings import Settings

pytestmark = [pytest.mark.anyio, pytest.mark.db]

# What the test jobs saw, by user.
_task_counts: dict[UUID, int] = {}
_runs: defaultdict[UUID, list[tuple[str, float]]] = defaultdict(list)


async def _count_tasks(user: UserScope) -> None:
    async with user.session() as db:
        _task_counts[user.user_id] = await db.scalar(select(func.count()).select_from(Task)) or 0


count_tasks = user_job("test.count_tasks")(_count_tasks)
also_count_tasks = user_job("test.also_count_tasks")(_count_tasks)


@user_job("test.slow", per_user_lock="slow")
async def slow(user: UserScope) -> None:
    loop = asyncio.get_running_loop()
    _runs[user.user_id].append(("start", loop.time()))
    await asyncio.sleep(0.3)
    _runs[user.user_id].append(("end", loop.time()))


@user_job("test.fail")
async def fail(_user: UserScope) -> None:
    raise RuntimeError("the job broke")


class Picked(BaseModel):
    task_ids: list[UUID]


_picked: dict[UUID, Picked] = {}


@user_job("test.pick", args=Picked)
async def pick(user: UserScope, picked: Picked) -> None:
    _picked[user.user_id] = picked


class ServiceDownError(Exception):
    pass


# What each user's flaky job raises on its next runs; it works once they're used up.
_failures: defaultdict[UUID, list[Exception]] = defaultdict(list)


@user_job("test.flaky", retry=Retry(on=(ServiceDownError,), retries=1, backoff=60))
async def flaky(user: UserScope) -> None:
    if _failures[user.user_id]:
        raise _failures[user.user_id].pop(0)


@user_job("test.tapped_again", retry=Retry(on=(ServiceDownError,), retries=1, backoff=60))
async def tapped_again(user: UserScope) -> None:
    if _failures[user.user_id]:
        # The person taps again while this run waits for the service, which
        # then fails. (Delayed, so the worker doesn't run the copy right away.)
        async with user.session() as db:
            await tapped_again.defer(db, user.user_id, coalesce=True, delay=timedelta(hours=1))
        raise _failures[user.user_id].pop(0)


@user_job(
    "test.pick_flaky",
    args=Picked,
    retry=Retry(on=(ServiceDownError,), retries=1, backoff=60),
)
async def pick_flaky(user: UserScope, picked: Picked) -> None:
    if _failures[user.user_id]:
        raise _failures[user.user_id].pop(0)
    _picked[user.user_id] = picked


@pytest.fixture
def queue_settings(fresh_url: str) -> Settings:
    return make_settings(fresh_url)


@pytest.fixture
async def users(fresh_database: Database) -> AsyncGenerator[tuple[UUID, UUID]]:
    alice, bob = await new_user(fresh_database), await new_user(fresh_database)
    yield alice, bob
    for user in (alice, bob):
        _task_counts.pop(user, None)
        _runs.pop(user, None)
        _picked.pop(user, None)
        _failures.pop(user, None)


async def _add_tasks(database: Database, user_id: UUID, count: int) -> None:
    async with database.user_session(user_id) as db:
        db.add_all(Task(user_id=user_id, title=f"Task {n}") for n in range(count))


# Queueing in the caller's transaction.


async def test_a_job_queued_in_a_transaction_exists_only_once_it_commits(
    fresh_database: Database, fresh_url: str, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users

    async def queue_then_fail() -> None:
        async with fresh_database.user_session(alice) as db:
            await count_tasks.defer(db, alice)
            raise RuntimeError("rolled back")

    with pytest.raises(RuntimeError, match="rolled back"):
        await queue_then_fail()
    assert queued_jobs(fresh_url, "test.count_tasks") == []

    async with fresh_database.user_session(alice) as db:
        await count_tasks.defer(db, alice)
    [job] = queued_jobs(fresh_url, "test.count_tasks")
    assert (job.status, job.args) == ("todo", {"user_id": str(alice)})


async def test_a_users_session_queues_jobs_only_for_that_user(
    fresh_database: Database, fresh_url: str, users: tuple[UUID, UUID]
) -> None:
    alice, bob = users

    async with fresh_database.user_session(alice) as db:
        with pytest.raises(ValueError, match="only for that user"):
            await count_tasks.defer(db, bob)
    async with fresh_database.system_session() as db:
        await count_tasks.defer(db, bob)

    assert [job.args["user_id"] for job in queued_jobs(fresh_url)] == [str(bob)]


async def test_coalescing_leaves_one_waiting_job_and_the_transaction_intact(
    fresh_database: Database, fresh_url: str, users: tuple[UUID, UUID]
) -> None:
    alice, bob = users

    async with fresh_database.user_session(alice) as db:
        first = await count_tasks.defer(db, alice, coalesce=True)
        second = await count_tasks.defer(db, alice, coalesce=True)
        db.add(Task(user_id=alice, title="Written after the coalesced job"))
    async with fresh_database.user_session(alice) as db:
        third = await count_tasks.defer(db, alice, coalesce=True)
        tasks = await db.scalar(select(func.count()).select_from(Task))
    async with fresh_database.user_session(bob) as db:
        for_bob = await count_tasks.defer(db, bob, coalesce=True)

    assert (first, second, third, for_bob) == (True, False, False, True)
    assert tasks == 1
    assert sorted(job.args["user_id"] for job in queued_jobs(fresh_url)) == sorted(
        [str(alice), str(bob)]
    )


async def test_without_coalescing_every_request_queues_a_job(
    fresh_database: Database, fresh_url: str, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users

    for _ in range(2):
        async with fresh_database.user_session(alice) as db:
            assert await count_tasks.defer(db, alice)

    assert len(queued_jobs(fresh_url)) == 2


# Running.


async def test_a_user_job_sees_only_its_users_rows(
    fresh_database: Database, queue_settings: Settings, users: tuple[UUID, UUID]
) -> None:
    alice, bob = users
    await _add_tasks(fresh_database, alice, 2)
    await _add_tasks(fresh_database, bob, 3)
    async with fresh_database.system_session() as db:
        for user in users:
            await count_tasks.defer(db, user)

    async with running_worker(queue_settings, fresh_database):
        await eventually(lambda: len(_task_counts.keys() & set(users)) == 2)

    assert (_task_counts[alice], _task_counts[bob]) == (2, 3)


async def test_jobs_with_one_per_user_lock_take_turns_for_each_user(
    fresh_database: Database, queue_settings: Settings, users: tuple[UUID, UUID]
) -> None:
    alice, bob = users
    async with fresh_database.system_session() as db:
        for user in (alice, alice, bob):
            await slow.defer(db, user)

    async with running_worker(queue_settings, fresh_database):
        await eventually(lambda: len(_runs[alice]) + len(_runs[bob]) == 6)

    first, second = _intervals(_runs[alice])
    [bobs] = _intervals(_runs[bob])
    assert first[1] <= second[0], "alice's two jobs overlapped"
    assert bobs[0] < first[1], "bob's job waited for alice's, though their locks differ"


async def test_a_failing_job_is_reported_and_marked_failed(
    fresh_database: Database,
    fresh_url: str,
    queue_settings: Settings,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    alice, _ = users
    async with fresh_database.user_session(alice) as db:
        await fail.defer(db, alice)

    async with running_worker(queue_settings, fresh_database):
        await eventually(lambda: queued_jobs(fresh_url)[0].status == "failed")

    [failed] = logs.events("job_failed")
    assert failed["job"] == "test.fail"
    assert failed["user_id"] == str(alice)
    assert failed["error"] == "RuntimeError"


async def test_successful_jobs_are_deleted(
    fresh_database: Database, fresh_url: str, queue_settings: Settings, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    async with fresh_database.user_session(alice) as db:
        await count_tasks.defer(db, alice)

    async with running_worker(queue_settings, fresh_database):
        await eventually(lambda: queued_jobs(fresh_url) == [])


async def test_a_job_gets_its_arguments_back(
    fresh_database: Database, fresh_url: str, queue_settings: Settings, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    picked = Picked(task_ids=[uuid4(), uuid4()])
    async with fresh_database.user_session(alice) as db:
        await pick.defer(db, alice, picked)
    [job] = queued_jobs(fresh_url, "test.pick")

    await run_until_idle(queue_settings, fresh_database)

    assert job.args == {
        "user_id": str(alice),
        "args": {"task_ids": [str(t) for t in picked.task_ids]},
    }
    assert _picked[alice] == picked


async def test_a_delayed_job_waits(
    fresh_database: Database, fresh_url: str, queue_settings: Settings, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    async with fresh_database.user_session(alice) as db:
        await count_tasks.defer(db, alice, delay=timedelta(minutes=15))

    await run_until_idle(queue_settings, fresh_database)

    [job] = queued_jobs(fresh_url, "test.count_tasks")
    assert job.status == "todo"
    assert 14 * 60 < job.due_in <= 15 * 60
    assert alice not in _task_counts

    make_due(fresh_url)
    await run_until_idle(queue_settings, fresh_database)
    assert _task_counts[alice] == 0


async def test_a_job_that_works_on_its_retry_is_not_reported(
    fresh_database: Database,
    fresh_url: str,
    queue_settings: Settings,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    alice, _ = users
    _failures[alice] = [ServiceDownError()]
    async with fresh_database.user_session(alice) as db:
        await flaky.defer(db, alice)

    await run_until_idle(queue_settings, fresh_database)
    queued = queued_jobs(fresh_url)
    assert len(queued) == 1, queued
    [waiting] = queued
    assert (waiting.status, waiting.args) == ("todo", {"user_id": str(alice), "attempt": 1})
    assert 0 < waiting.due_in <= 60
    make_due(fresh_url)
    await run_until_idle(queue_settings, fresh_database)

    assert queued_jobs(fresh_url) == []
    [retrying] = logs.events("job_retrying")
    assert (retrying["job"], retrying["error"], retrying["attempt"]) == (
        "test.flaky",
        "ServiceDownError",
        1,
    )
    assert logs.events("job_failed") == []


async def test_a_job_that_fails_its_last_retry_is_reported(
    fresh_database: Database,
    fresh_url: str,
    queue_settings: Settings,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    alice, _ = users
    _failures[alice] = [ServiceDownError(), ServiceDownError()]
    async with fresh_database.user_session(alice) as db:
        await flaky.defer(db, alice)

    await run_until_idle(queue_settings, fresh_database)
    make_due(fresh_url)
    await run_until_idle(queue_settings, fresh_database)

    [job] = queued_jobs(fresh_url)
    assert job.status == "failed"
    assert len(logs.events("job_retrying")) == 1
    [failed] = logs.events("job_failed")
    assert failed["error"] == "ServiceDownError"


async def test_a_retry_keeps_the_jobs_arguments(
    fresh_database: Database, fresh_url: str, queue_settings: Settings, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    _failures[alice] = [ServiceDownError()]
    picked = Picked(task_ids=[uuid4()])
    async with fresh_database.user_session(alice) as db:
        await pick_flaky.defer(db, alice, picked)

    await run_until_idle(queue_settings, fresh_database)
    make_due(fresh_url)
    await run_until_idle(queue_settings, fresh_database)

    assert _picked[alice] == picked
    assert queued_jobs(fresh_url) == []


async def test_a_retry_coalesces_with_a_copy_queued_meanwhile(
    fresh_database: Database,
    fresh_url: str,
    queue_settings: Settings,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    # Procrastinate's own retry would put the failed job back in the queue,
    # which the waiting copy's queueing lock refuses: the job stayed `doing`.
    alice, _ = users
    _failures[alice] = [ServiceDownError()]
    async with fresh_database.user_session(alice) as db:
        await tapped_again.defer(db, alice, coalesce=True)

    await run_until_idle(queue_settings, fresh_database)

    # Only the copy waits; the retry joined it, and no job is left `doing`.
    [waiting] = queued_jobs(fresh_url)
    assert (waiting.status, waiting.args) == ("todo", {"user_id": str(alice)})
    assert len(logs.events("job_retrying")) == 1
    make_due(fresh_url)
    await run_until_idle(queue_settings, fresh_database)
    assert queued_jobs(fresh_url) == []
    assert logs.events("job_failed") == []


async def test_a_job_is_retried_only_for_the_errors_it_names(
    fresh_database: Database,
    fresh_url: str,
    queue_settings: Settings,
    users: tuple[UUID, UUID],
    logs: LogCapture,
) -> None:
    alice, _ = users
    _failures[alice] = [RuntimeError("a bug, not an outage")]
    async with fresh_database.user_session(alice) as db:
        await flaky.defer(db, alice)

    await run_until_idle(queue_settings, fresh_database)

    [job] = queued_jobs(fresh_url)
    assert job.status == "failed"
    assert logs.events("job_retrying") == []
    [failed] = logs.events("job_failed")
    assert failed["error"] == "RuntimeError"


# The fan-out.


def _due(users: Iterable[UUID]) -> jobs.DueQuery:
    wanted = list(users)

    async def due(db: AsyncSession) -> list[UUID]:
        return list(await db.scalars(select(User.id).where(User.id.in_(wanted))))

    return due


async def _broken(_db: AsyncSession) -> list[UUID]:
    raise RuntimeError("this kind's query broke")


async def test_the_fan_out_queues_one_job_per_due_user_and_coalesces_a_backlog(
    fresh_database: Database, fresh_url: str, users: tuple[UUID, UUID]
) -> None:
    alice, bob = users
    kind = PeriodicKind("test_counts", due=_due([alice, bob]), job=count_tasks)

    first = await jobs.fan_out(fresh_database, [kind])
    second = await jobs.fan_out(fresh_database, [kind])

    assert (first.queued, first.coalesced) == ({"test_counts": 2}, {"test_counts": 0})
    assert (second.queued, second.coalesced) == ({"test_counts": 0}, {"test_counts": 2})
    waiting = queued_jobs(fresh_url, "test.count_tasks")
    assert sorted(job.queueing_lock or "" for job in waiting) == sorted(
        f"test.count_tasks:{user}" for user in users
    )


async def test_a_failing_kind_does_not_stop_the_others(
    fresh_database: Database, fresh_url: str, users: tuple[UUID, UUID], logs: LogCapture
) -> None:
    alice, _ = users
    kinds = [
        PeriodicKind("test_broken", due=_broken, job=count_tasks),
        PeriodicKind("test_fine", due=_due([alice]), job=also_count_tasks),
    ]

    result = await jobs.fan_out(fresh_database, kinds)

    assert result.failed == ["test_broken"]
    assert result.queued == {"test_fine": 1}
    assert [job.task_name for job in queued_jobs(fresh_url)] == ["test.also_count_tasks"]
    assert [event["kind"] for event in logs.events("fan_out_failed")] == ["test_broken"]


async def test_a_fan_out_with_nobody_due_logs_nothing(
    fresh_database: Database, fresh_url: str, logs: LogCapture
) -> None:
    kind = PeriodicKind("test_counts", due=_due([]), job=count_tasks)

    result = await jobs.fan_out(fresh_database, [kind])

    assert result.queued == {"test_counts": 0}
    assert logs.events("fanned_out") == []
    assert queued_jobs(fresh_url) == []


async def test_the_fan_out_queues_again_once_the_jobs_ran(
    fresh_database: Database, fresh_url: str, queue_settings: Settings, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    kind = PeriodicKind("test_counts", due=_due([alice]), job=count_tasks)
    await jobs.fan_out(fresh_database, [kind])

    async with running_worker(queue_settings, fresh_database):
        await eventually(lambda: alice in _task_counts)
        await eventually(lambda: queued_jobs(fresh_url, "test.count_tasks") == [])

    assert (await jobs.fan_out(fresh_database, [kind])).queued == {"test_counts": 1}


# The queue's upkeep.


async def test_a_stalled_job_goes_back_in_the_queue(
    fresh_database: Database, fresh_url: str, queue_settings: Settings, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    async with fresh_database.user_session(alice) as db:
        await slow.defer(db, alice, coalesce=True)
    [job] = queued_jobs(fresh_url)
    stall(fresh_url, job.id)

    async with jobs.queue_open(queue_settings):
        found = await jobs.retry_stalled_jobs()

    assert found == StalledJobs(retried=1, failed=0)
    assert [queued.status for queued in queued_jobs(fresh_url)] == ["todo"]


async def test_a_stalled_job_already_waiting_again_is_marked_failed(
    fresh_database: Database, fresh_url: str, queue_settings: Settings, users: tuple[UUID, UUID]
) -> None:
    alice, _ = users
    async with fresh_database.user_session(alice) as db:
        await slow.defer(db, alice, coalesce=True)
    [stalled] = queued_jobs(fresh_url)
    stall(fresh_url, stalled.id)
    async with fresh_database.user_session(alice) as db:
        assert await slow.defer(db, alice, coalesce=True)

    async with jobs.queue_open(queue_settings):
        found = await jobs.retry_stalled_jobs()

    assert found == StalledJobs(retried=0, failed=1)
    assert [job.status for job in queued_jobs(fresh_url)] == ["failed", "todo"]


def _intervals(events: list[tuple[str, float]]) -> list[tuple[float, float]]:
    starts = [at for kind, at in events if kind == "start"]
    ends = [at for kind, at in events if kind == "end"]
    return list(zip(starts, ends, strict=True))
