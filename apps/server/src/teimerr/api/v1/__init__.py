"""The versioned API the app uses. Endpoints arrive from 0.4 on.

Adding an endpoint or an optional field is fine; removing or changing one
needs a new version (CI runs oasdiff against the base branch).
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1")
