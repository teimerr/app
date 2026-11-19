"""Deleting what nobody can use any more.

An hourly system job (`teimerr.worker`) runs this as teimerr_system. Every
read already ignores what has expired, so this only keeps the tables small;
each service deletes its own rows.
"""

from dataclasses import dataclass

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from teimerr.services import invites, oauth_codes, rate_limits, sessions, setup

log = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Deleted:
    oauth_codes: int
    setup_codes: int
    invites: int
    device_sessions: int
    rate_limits: int


async def delete_expired(db: AsyncSession) -> Deleted:
    deleted = Deleted(
        oauth_codes=await oauth_codes.delete_expired(db),
        setup_codes=await setup.delete_spent(db),
        invites=await invites.delete_expired(db),
        device_sessions=await sessions.delete_ended(db),
        rate_limits=await rate_limits.delete_old(db),
    )
    log.info(
        "expired_rows_deleted",
        oauth_codes=deleted.oauth_codes,
        setup_codes=deleted.setup_codes,
        invites=deleted.invites,
        device_sessions=deleted.device_sessions,
        rate_limits=deleted.rate_limits,
    )
    return deleted
