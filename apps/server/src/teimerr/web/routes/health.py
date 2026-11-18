"""Health checks for deployments, outside the versioned API.

/healthz says the process is up. /readyz also needs the database, so a load
balancer can hold traffic back while Postgres is unreachable or `teimerr
migrate` hasn't run yet.
"""

import asyncio
from typing import Literal

import structlog
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from teimerr.db.database import Database
from teimerr.web.deps import DatabaseDep
from teimerr.web.errors import ApiError

READY_TIMEOUT_SECONDS = 3

router = APIRouter(tags=["health"])
log = structlog.stdlib.get_logger(__name__)


class Health(BaseModel):
    status: Literal["ok"]


@router.get("/healthz")
async def healthz() -> Health:
    return Health(status="ok")


@router.get("/readyz")
async def readyz(database: DatabaseDep) -> Health:
    try:
        async with asyncio.timeout(READY_TIMEOUT_SECONDS):
            await database.ping()
    except (TimeoutError, OSError, SQLAlchemyError) as error:
        if await _roles_missing(database):
            log.error("database_not_migrated", hint="run `teimerr migrate`")
            raise ApiError(503, "The database isn't set up yet: run `teimerr migrate`.") from error
        log.warning("database_unreachable", error=str(error) or type(error).__name__)
        raise ApiError(503, "The database is unreachable.") from error
    return Health(status="ok")


async def _roles_missing(database: Database) -> bool:
    # Postgres reports a missing startup role only as a localized message, so
    # ask it directly. Any failure here means the database really is unreachable.
    try:
        async with asyncio.timeout(READY_TIMEOUT_SECONDS):
            return await database.roles_missing()
    except TimeoutError, OSError, SQLAlchemyError:
        return False
