"""The worker: `teimerr worker` runs every job, and this module defines the system jobs.

System jobs are the only cross-user jobs, and all of them are here
(test_jobs), of two kinds:

- **The fan-out** starts periodic per-user work. Every minute it asks each
  kind in `PERIODIC_KINDS` which users are due and queues that kind's user
  job for each, coalesced (`teimerr.jobs.fan_out`). It writes nothing but jobs.
- **Housekeeping** deletes expired rows and old jobs, and puts back jobs whose
  worker died.

User jobs live with the services they call; the worker imports every service
module, so it knows them all.
"""

import importlib
import pkgutil

import structlog

from teimerr import jobs, services
from teimerr.db.database import Database, create_db_engine
from teimerr.jobs import PeriodicKind, system_job
from teimerr.services import housekeeping
from teimerr.settings import Settings

log = structlog.stdlib.get_logger(__name__)

# Periodic per-user work, each with its query for the users due. Phase 2 adds
# calendar sync, the nightly replan, the unplaced retry and ended slots.
PERIODIC_KINDS: list[PeriodicKind] = []


@system_job("fan_out", cron="* * * * *")
async def fan_out(database: Database) -> None:
    await jobs.fan_out(database, PERIODIC_KINDS)


@system_job("retry_stalled_jobs", cron="* * * * *")
async def retry_stalled_jobs(_database: Database) -> None:
    # Every minute, not hourly: a stalled job holds its per-user lock.
    await jobs.retry_stalled_jobs()


@system_job("housekeeping", cron="17 * * * *")
async def delete_expired(database: Database) -> None:
    async with database.system_session() as db:
        await housekeeping.delete_expired(db)
    await jobs.delete_old_jobs()


def import_user_jobs() -> None:
    """Import every service module, so the worker knows the user jobs defined there."""
    for module in pkgutil.walk_packages(services.__path__, f"{services.__name__}."):
        importlib.import_module(module.name)


async def run(settings: Settings) -> None:
    """Run jobs until SIGINT or SIGTERM."""
    import_user_jobs()
    database = Database(create_db_engine(settings))
    log.info("worker_started", system_jobs=[job.name for job in jobs.system_jobs()])
    try:
        await jobs.run_worker(settings, database)
    finally:
        await database.dispose()
