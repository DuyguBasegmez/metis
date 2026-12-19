"""Owner: B. POST /api/events → 202 (SCOPE-v2.md 4.3, 4.4).

Until the trigger gate lands, events are stored or logged only: `handwriting_block_done` keeps
the latest block for check-my-work, and every event is recorded in the decision log as
`stay_silent` so the panel shows that Metis saw it and chose not to act.
"""

from fastapi import APIRouter, HTTPException

from app.agent.runtime import blocks, decisions
from app.contracts.models import EventAccepted, MetisEvent

router = APIRouter()


@router.post("/events", status_code=202)
async def post_event(event: MetisEvent) -> EventAccepted:
    e = event.root
    if e.type == "handwriting_block_done":
        if not e.viewport_png:
            raise HTTPException(400, "viewport_png is required for handwriting_block_done (SCOPE-v2.md 4.4)")
        blocks.put(e)
    decisions.record(
        e.doc_id,
        trigger=e.type,
        options=["stay_silent"],
        chosen="stay_silent",
        rationale="Proactive help is not enabled yet; the event is recorded"
        + (" and the handwriting is kept for check-my-work." if e.type == "handwriting_block_done" else "."),
    )
    return EventAccepted()
