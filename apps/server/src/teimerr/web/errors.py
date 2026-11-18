"""Every error response is a Problem Details object (RFC 9457).

Code raises `ApiError`; the handlers below also turn FastAPI's validation
errors and Starlette's routing errors (404, 405) into problems.
`RequestContextMiddleware` renders unhandled exceptions as a 500 problem.

All problems use the type `about:blank`, so the status code says what went
wrong. When an endpoint needs a problem type the app must tell apart, that
endpoint defines it.
"""

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# Only the handler below may touch HTTPException; code raises ApiError.
from starlette.exceptions import HTTPException  # noqa: TID251

from teimerr.web.request_id import current_request_id

PROBLEM_MEDIA_TYPE = "application/problem+json"


class FieldError(BaseModel):
    loc: list[str | int] = Field(description="Where the invalid value is, e.g. body, title")
    msg: str
    type: str


class Problem(BaseModel):
    """An error, in the Problem Details format (RFC 9457)."""

    type: str = "about:blank"
    title: str = Field(description="The HTTP status phrase")
    status: int
    detail: str | None = None
    request_id: str | None = Field(
        default=None, description="Also in the X-Request-ID header and the server's logs"
    )
    errors: list[FieldError] | None = Field(
        default=None, description="Only on 422: which parts of the request were invalid"
    )


class ApiError(Exception):
    """Raise to answer with a problem response."""

    def __init__(
        self, status: int, detail: str | None = None, *, headers: Mapping[str, str] | None = None
    ) -> None:
        if not 400 <= status <= 599 or status not in HTTPStatus:
            raise ValueError(f"ApiError needs a standard 4xx or 5xx status, not {status}")
        super().__init__(status, detail)
        self.status = status
        self.detail = detail
        self.headers = headers


def problem_response(
    status: int,
    detail: str | None = None,
    *,
    errors: list[FieldError] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    problem = Problem(
        title=HTTPStatus(status).phrase,
        status=status,
        detail=detail,
        request_id=current_request_id(),
        errors=errors,
    )
    return JSONResponse(
        problem.model_dump(mode="json", exclude_none=True),
        status_code=status,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError) -> JSONResponse:
        return problem_response(error.status, error.detail, headers=error.headers)

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException) -> JSONResponse:
        # Starlette raises these for unknown paths (404) and methods (405).
        phrase = HTTPStatus(error.status_code).phrase
        detail = error.detail if error.detail != phrase else None
        return problem_response(error.status_code, detail, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
        # loc, msg and type only: pydantic's `input` would echo the request back.
        errors = [
            FieldError(loc=list(item["loc"]), msg=item["msg"], type=item["type"])
            for item in error.errors()
        ]
        return problem_response(422, "The request is invalid.", errors=errors)


# Declared on the app, so every operation documents its errors. It also stops
# FastAPI from adding its own 422 schema, which isn't a problem object.
PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    "default": {"model": Problem, "description": "Problem Details (RFC 9457)"},
}


def use_problem_media_type(spec: dict[str, Any]) -> None:
    """File the documented error schema under application/problem+json.

    FastAPI files every response model under the route's own media type
    (application/json, or text/html for an HTML route); errors are always
    sent as application/problem+json.
    """
    for path_item in spec.get("paths", {}).values():
        for operation in path_item.values():
            default = operation["responses"]["default"]
            (problem,) = default["content"].values()
            default["content"] = {PROBLEM_MEDIA_TYPE: problem}
