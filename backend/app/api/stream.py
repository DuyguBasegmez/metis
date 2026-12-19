"""Owner: B. Long-lived SSE stream per open document (SCOPE-v2.md 4.5).

All backend → client messages for a document arrive here. A `ping` is sent after 15 s
without other traffic so proxies keep the connection open.
"""

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse

from app.agent.hub import StreamHub, hub

router = APIRouter()

PING_SECONDS = 15.0


async def stream_messages(h: StreamHub, doc_id: str, ping_seconds: float = PING_SECONDS) -> AsyncIterator[dict]:
    async with h.subscribe(doc_id) as queue:
        yield {"event": "ping", "data": json.dumps({})}  # flush headers so EventSource opens immediately
        while True:
            try:
                name, data = await asyncio.wait_for(queue.get(), timeout=ping_seconds)
            except TimeoutError:
                yield {"event": "ping", "data": json.dumps({})}
                continue
            yield {"event": name, "data": data}


@router.get("/stream")
async def stream(doc_id: str):
    return EventSourceResponse(stream_messages(hub, doc_id))
