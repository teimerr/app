"""Keep user data out of logs and error reports.

Some libraries put values into their exception messages: Postgres quotes the
conflicting row ("Key (email)=(…) already exists"), pydantic and FastAPI quote
the invalid input or response. Logs and error reports keep the type and the
stack trace of those exceptions, and replace the message.
"""

import traceback
from types import TracebackType

DATA_BEARING_MODULES = frozenset({"fastapi", "psycopg", "pydantic", "pydantic_core", "sqlalchemy"})
REMOVED_MESSAGE = "[removed: this library's messages can contain user data]"

type ExcInfo = tuple[type[BaseException], BaseException, TracebackType | None]


def is_data_bearing(qualified_type: str | None) -> bool:
    """Takes a module (`psycopg.errors`) or a qualified type (`psycopg.errors.UniqueViolation`)."""
    return (qualified_type or "").split(".")[0] in DATA_BEARING_MODULES


def format_exception_redacted(exc_info: ExcInfo) -> str:
    """Like traceback.format_exception, with data-bearing messages replaced."""
    root = traceback.TracebackException(*exc_info)
    pending = [root]
    seen: set[int] = set()
    while pending:
        part = pending.pop()
        if id(part) in seen:
            continue
        seen.add(id(part))
        if is_data_bearing(part.exc_type_str):
            # The message has no public setter; test_request_context pins this.
            part._str = REMOVED_MESSAGE  # pyright: ignore[reportAttributeAccessIssue]
        pending.extend(p for p in (part.__cause__, part.__context__) if p is not None)
        pending.extend(part.exceptions or [])
    return "".join(root.format()).rstrip("\n")
