"""The worker module: where system jobs are defined, and what they do when they run."""

import sys
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from factories import device_session, new_user
from support import LogCapture, eventually, make_settings, queued_jobs, running_worker
from teimerr import jobs, services, worker
from teimerr.db.database import Database
from teimerr.db.models import DeviceSession


def test_system_jobs_are_all_defined_in_the_worker_module() -> None:
    defined = {(job.name, job.module) for job in jobs.system_jobs()}

    # Cross-user jobs are listed in one place, so they can be reviewed in one
    # place: a fan-out and housekeeping (decision 0023).
    assert defined == {
        ("fan_out", worker.__name__),
        ("retry_stalled_jobs", worker.__name__),
        ("housekeeping", worker.__name__),
    }


def test_the_worker_imports_every_service_and_so_knows_every_user_job() -> None:
    worker.import_user_jobs()

    assert f"{services.__name__}.housekeeping" in sys.modules
    assert f"{services.__name__}.live_updates" in sys.modules


@pytest.mark.anyio
@pytest.mark.db
async def test_housekeeping_runs_as_a_job(
    fresh_database: Database, fresh_url: str, logs: LogCapture
) -> None:
    settings = make_settings(fresh_url)
    user_id = await new_user(fresh_database)
    ended = device_session(user_id)
    ended.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    async with fresh_database.system_session() as db:
        db.add(ended)
    async with jobs.queue_open(settings):
        await jobs.queue.configure_task("housekeeping").defer_async(timestamp=0)

    async with running_worker(settings, fresh_database):
        await eventually(lambda: logs.events("expired_rows_deleted") != [])
        await eventually(lambda: queued_jobs(fresh_url, "housekeeping") == [])

    async with fresh_database.system_session() as db:
        assert await db.get(DeviceSession, ended.id) is None
        assert list(await db.scalars(select(DeviceSession.id))) == []
