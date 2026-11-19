"""The JSON log lines `teimerr web` and `teimerr worker` write."""

from uuid import uuid7

import structlog

from support import LogCapture


def test_ids_are_logged_as_plain_strings(logs: LogCapture) -> None:
    session_id = uuid7()

    structlog.stdlib.get_logger("test").info("session_created", session_id=session_id)

    [line] = logs.events("session_created")
    assert line["session_id"] == str(session_id)


def test_values_json_cannot_hold_are_logged_as_their_repr(logs: LogCapture) -> None:
    structlog.stdlib.get_logger("test").info("odd_value", value={1, 2})

    [line] = logs.events("odd_value")
    assert line["value"] == "{1, 2}"
