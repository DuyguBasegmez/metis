"""Owner: B. In-process fan-out of stream events to open `/api/stream` connections.

One hub per process (uvicorn runs with --workers 1, SCOPE-v2.md 4.0).
- Every open stream of a document receives every event of that document (two tabs → both).
- Events published while no stream is open are dropped; the turn itself still runs.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pydantic import BaseModel

from app.contracts.models import STREAM_EVENTS

log = logging.getLogger(__name__)

# model class -> SSE event name, so callers can't send a payload under the wrong name
_EVENT_NAME: dict[type[BaseModel], str] = {model: name for name, model in STREAM_EVENTS.items()}

# (event name, JSON data)
StreamMessage = tuple[str, str]


class StreamHub:
    def __init__(self, queue_size: int = 1000) -> None:
        self._subs: dict[str, set[asyncio.Queue[StreamMessage]]] = defaultdict(set)
        self._queue_size = queue_size

    @asynccontextmanager
    async def subscribe(self, doc_id: str) -> AsyncIterator[asyncio.Queue[StreamMessage]]:
        queue: asyncio.Queue[StreamMessage] = asyncio.Queue(self._queue_size)
        self._subs[doc_id].add(queue)
        try:
            yield queue
        finally:
            self._subs[doc_id].discard(queue)
            if not self._subs[doc_id]:
                del self._subs[doc_id]

    def publish(self, doc_id: str, event: BaseModel) -> int:
        """Send a contract stream event to every open stream of `doc_id`. Returns the receiver count."""
        name = _EVENT_NAME.get(type(event))
        if name is None:
            raise TypeError(f"{type(event).__name__} is not a stream event (see STREAM_EVENTS)")
        message = (name, event.model_dump_json())
        delivered = 0
        for queue in self._subs.get(doc_id, ()):
            try:
                queue.put_nowait(message)
                delivered += 1
            except asyncio.QueueFull:
                # A stuck client must never block a turn.
                log.warning("stream queue full for doc %s, dropping %s", doc_id, name)
        return delivered

    def subscriber_count(self, doc_id: str) -> int:
        return len(self._subs.get(doc_id, ()))


hub = StreamHub()
