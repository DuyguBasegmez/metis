"""Owner: B. Long-lived SSE stream per open document (SCOPE-v2.md 4.5).

Placeholder: only sends `ping` every 15 s so the frontend can wire up EventSource.
"""

import asyncio
import json

from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse

router = APIRouter()


@router.get("/stream")
async def stream(doc_id: str):
    async def events():
        while True:
            yield {"event": "ping", "data": json.dumps({})}
            await asyncio.sleep(15)

    return EventSourceResponse(events())
