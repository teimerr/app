"""The JSON log lines `teimerr web` and `teimerr worker` write."""

from uuid import uuid7

import structlog

from support import LogCapture


def test_ids_are_logged_as_plain_strings(logs: LogCapture) -> None:
    session_id = uuid7()

    structlog.stdlib.get_logger("test").info("session_created", session_id=session_id)

    [line] = logs.events("session_created")
    assert line["session_id"] == str(session_id)


class _Shaped:
    def __structlog__(self) -> str:
        return "shaped"


def test_other_values_json_cannot_hold_are_logged_as_structlog_would(logs: LogCapture) -> None:
    structlog.stdlib.get_logger("test").info("odd_values", plain={1, 2}, shaped=_Shaped())

    [line] = logs.events("odd_values")
    assert (line["plain"], line["shaped"]) == ("{1, 2}", "shaped")
