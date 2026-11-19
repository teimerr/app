"""Structured logs: one JSON object per line, on stderr.

Code logs with `structlog.stdlib.get_logger(__name__)` and key-value pairs
(`log.info("task_created", task_id=...)`). Records from libraries such as
uvicorn go through the same formatter. Every line carries the bound context:
`request_id` during a request, and `user_id` once login exists (0.4).
Tracebacks leave out the messages of libraries that quote user data
(teimerr.observability.redaction).
"""

import logging
import sys
from typing import Literal, TextIO
from uuid import UUID

import structlog
from structlog.typing import ExcInfo, Processor

from teimerr.observability.redaction import format_exception_redacted

_URL_LOGGING_CLIENTS = ("httpx2", "httpcore", "urllib3")

_SHARED: list[Processor] = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
]


def configure_logging(
    level: str, log_format: Literal["json", "console"], stream: TextIO | None = None
) -> None:
    structlog.configure(
        processors=[*_SHARED, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        # Module-level loggers would otherwise keep whatever configuration was
        # in place when they first logged, even if that was before this call.
        cache_logger_on_first_use=False,
    )
    rendering: list[Processor] = (
        # A plain traceback string, not structlog's dict tracebacks: those
        # include local variables, which can hold tokens and user content.
        [
            structlog.processors.ExceptionRenderer(format_exception_redacted),
            structlog.processors.JSONRenderer(default=_json_value),
        ]
        if log_format == "json"
        else [structlog.dev.ConsoleRenderer(exception_formatter=_console_exception)]
    )
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=_SHARED,
            processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, *rendering],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # uvicorn installs its own handlers unless told not to; send its records to ours.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # HTTP clients log every request's full URL at INFO, query string included,
    # and Google's APIs put sync and page tokens there.
    for name in _URL_LOGGING_CLIENTS:
        logging.getLogger(name).setLevel(
            max(logging.WARNING, logging.getLevelNamesMapping()[level])
        )


def _json_value(value: object) -> object:
    """IDs as the plain string a search for them finds, not `UUID('…')`.

    Anything else JSON can't hold goes as structlog's own fallback would: its
    `__structlog__()`, or its repr.
    """
    if isinstance(value, UUID):
        return str(value)
    to_log = getattr(value, "__structlog__", None)
    return to_log() if callable(to_log) else repr(value)


def _console_exception(sio: TextIO, exc_info: ExcInfo) -> None:
    sio.write("\n" + format_exception_redacted(exc_info))
