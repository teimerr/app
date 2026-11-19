"""This process's open event streams, fed by one LISTEN connection.

`LiveHub.run` keeps the connection (`teimerr.services.live_updates.listen`)
and hands each message to the streams it concerns:

- a change goes to the user's streams;
- a session that ended closes its streams, and is a change to the user's
  other streams (their list of sessions);
- a deleted account closes all its streams.

When the connection drops, the hub closes every stream: changes in the
meantime are lost, so the apps reconnect and refetch. Until it listens again,
no stream opens. The same happens when the server begins to shut down
(`stop`), so its streams end at once instead of holding up the shutdown.
"""

import asyncio
from collections import defaultdict
from datetime import timedelta
from uuid import UUID

import psycopg
import sentry_sdk
import structlog

from teimerr.services import live_updates
from teimerr.services.live_updates import AccountDeleted, Changed, Message, SessionEnded
from teimerr.settings import Settings

# A stream this far behind belongs to a client that stopped reading; it is
# closed, and the client refetches when it reconnects.
MAX_PENDING = 100
# How long opening a stream waits for the connection, say right after start.
_WAIT_FOR_LISTENING = timedelta(seconds=5)
_RECONNECT_FIRST = timedelta(seconds=1)
_RECONNECT_MAX = timedelta(seconds=30)

log = structlog.stdlib.get_logger(__name__)


class Stream:
    """One open event stream: one device session's view of its user's changes."""

    def __init__(self, user_id: UUID, session_id: UUID) -> None:
        self.user_id = user_id
        self.session_id = session_id
        self._pending: asyncio.Queue[Changed | None] = asyncio.Queue(maxsize=MAX_PENDING)
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def push(self, change: Changed) -> None:
        if self._closed:
            return
        try:
            self._pending.put_nowait(change)
        except asyncio.QueueFull:
            log.warning("live_stream_overflowed", session_id=self.session_id)
            self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        while not self._pending.empty():
            self._pending.get_nowait()
        self._pending.put_nowait(None)

    async def next(self) -> Changed | None:
        """The next change, or None once the stream is closed."""
        if self._closed and self._pending.empty():
            return None
        return await self._pending.get()


class LiveHub:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._streams: defaultdict[UUID, set[Stream]] = defaultdict(set)
        self._listening = asyncio.Event()
        self._stopping = False

    @property
    def listening(self) -> bool:
        return self._listening.is_set()

    async def run(self) -> None:
        """Listen until cancelled, reconnecting with backoff after a drop or an error."""
        delay = _RECONNECT_FIRST
        while True:
            try:
                async with live_updates.listen(self._settings) as messages:
                    self._listening.set()
                    delay = _RECONNECT_FIRST
                    log.info("live_updates_listening")
                    async for message in messages:
                        self._dispatch(message)
            except Exception as error:
                # A dropped connection usually (OSError, TimeoutError, a psycopg
                # error); anything else is a bug, but must not end live updates
                # for this process for good.
                log.warning("live_updates_lost", error=type(error).__name__)
                if not isinstance(error, (OSError, TimeoutError, psycopg.Error)):
                    sentry_sdk.capture_exception(error)
            finally:
                self._listening.clear()
                self.close_all()
            await asyncio.sleep(delay.total_seconds())
            delay = min(delay * 2, _RECONNECT_MAX)

    def stop(self) -> None:
        """End every stream and open no more: the server is shutting down."""
        self._stopping = True
        self.close_all()

    async def open(self, user_id: UUID, session_id: UUID) -> Stream | None:
        """A stream for the session, or None if the hub can't listen right now.

        Once this returns a stream, every change committed afterwards reaches it.
        """
        if self._stopping:
            return None
        try:
            async with asyncio.timeout(_WAIT_FOR_LISTENING.total_seconds()):
                await self._listening.wait()
        except TimeoutError:
            return None
        if self._stopping:
            return None
        stream = Stream(user_id, session_id)
        self._streams[user_id].add(stream)
        return stream

    def discard(self, stream: Stream) -> None:
        stream.close()
        streams = self._streams.get(stream.user_id)
        if streams is not None:
            streams.discard(stream)
            if not streams:
                del self._streams[stream.user_id]

    def close_all(self) -> None:
        for streams in list(self._streams.values()):
            for stream in list(streams):
                self.discard(stream)

    def _dispatch(self, message: Message) -> None:
        streams = list(self._streams.get(message.user_id, ()))
        match message:
            case Changed():
                for stream in streams:
                    stream.push(message)
            case SessionEnded(session_id=session_id):
                change = Changed(user_id=message.user_id, resource="session", id=session_id)
                for stream in streams:
                    if stream.session_id == session_id:
                        self.discard(stream)
                    else:
                        stream.push(change)
            case AccountDeleted():
                for stream in streams:
                    self.discard(stream)
