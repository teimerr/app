"""Health checks for deployments, outside the versioned API.

/healthz says the process is up. /readyz also needs the database, so a load
balancer can hold traffic back while Postgres is unreachable.
"""

import asyncio
from typing import Literal

import structlog
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from teimerr.api.deps import EngineDep
from teimerr.db import ping
from teimerr.errors import ApiError

READY_TIMEOUT_SECONDS = 3

router = APIRouter(tags=["health"])
log = structlog.stdlib.get_logger(__name__)


class Health(BaseModel):
    status: Literal["ok"]


@router.get("/healthz")
async def healthz() -> Health:
    return Health(status="ok")


@router.get("/readyz")
async def readyz(engine: EngineDep) -> Health:
    try:
        async with asyncio.timeout(READY_TIMEOUT_SECONDS):
            await ping(engine)
    except (TimeoutError, OSError, SQLAlchemyError) as error:
        log.warning("database_unreachable", error=str(error) or type(error).__name__)
        raise ApiError(503, "The database is unreachable.") from error
    return Health(status="ok")
