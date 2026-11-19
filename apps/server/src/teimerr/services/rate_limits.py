"""Per-address limits on the login endpoints, counted in Postgres.

Several web processes share the counts, which an in-memory limiter couldn't
do (CLAUDE.md: no per-user state in process memory). Each limit counts hits
per fixed window. The address is stored only as a keyed hash.
"""

import math
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, literal
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.db.models import RateLimit
from teimerr.services.keys import InstanceKeys

# Windows older than this can't be counted any more and are deleted.
_KEEP = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class Limit:
    name: str
    hits: int
    window: timedelta


# Pages a person clicks through to sign in or accept an invite.
LOGIN = Limit("login", hits=30, window=timedelta(minutes=1))
# Token swaps and refreshes. Many devices behind one address (an office) share it.
TOKEN = Limit("token", hits=120, window=timedelta(minutes=1))
# The setup pages: a few attempts at a code or a client, page views included.
# Codes can't be guessed; this keeps the log quiet.
SETUP = Limit("setup", hits=30, window=timedelta(minutes=10))


async def hit(db: AsyncSession, keys: InstanceKeys, limit: Limit, client: str) -> int | None:
    """Count one request. Seconds until the window ends if over the limit, otherwise None."""
    seconds = limit.window.total_seconds()
    # The start of the current window, aligned to the epoch.
    window_start = func.to_timestamp(
        func.floor(func.extract("epoch", func.now()) / seconds) * seconds
    )
    statement = insert(RateLimit).values(
        bucket=keys.rate_limit_bucket(limit.name, client), window_start=window_start, hits=1
    )
    upsert = statement.on_conflict_do_update(
        index_elements=[RateLimit.bucket, RateLimit.window_start],
        set_={"hits": RateLimit.hits + 1},
    )
    window_end = RateLimit.window_start + literal(limit.window)
    result = await db.execute(
        upsert.returning(RateLimit.hits, func.extract("epoch", window_end - func.now()))
    )
    hits, remaining = result.one()
    await delete_old(db)
    if hits <= limit.hits:
        return None
    return max(1, math.ceil(remaining))


async def delete_old(db: AsyncSession) -> int:
    """Windows too old to count. Hits do this as they come; housekeeping, in quiet hours."""
    deleted = await db.execute(
        delete(RateLimit).where(RateLimit.window_start < func.now() - _KEEP).returning(RateLimit.id)
    )
    return len(deleted.all())
