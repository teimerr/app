from importlib.metadata import version
from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

health_router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: Literal["ok"]


@health_router.get("/healthz")
async def healthz() -> Health:
    return Health(status="ok")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Teimerr",
        version=version("teimerr-server"),
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
    )
    app.include_router(health_router)
    return app
