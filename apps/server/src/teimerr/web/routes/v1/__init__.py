"""The versioned API the app uses.

Adding an endpoint or an optional field is fine; removing or changing one
needs a new version (CI runs oasdiff against the base branch).
"""

from fastapi import APIRouter

from teimerr.web.routes.v1 import admin, events, me, setup, tasks

router = APIRouter(prefix="/api/v1")
router.include_router(me.router)
router.include_router(admin.router)
router.include_router(events.router)
router.include_router(tasks.router)
router.include_router(setup.router)
