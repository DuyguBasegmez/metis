"""Owner: B. POST /api/events → 202 (SCOPE-v2.md 3, 4.3, 4.4).

Every event goes through the trigger gate, which logs a decision for each one (silence included).
`handwriting_block_done` is also kept as the latest block for check-my-work.
"""

from fastapi import APIRouter, Depends, HTTPException

from app.agent.runtime import blocks, gate
from app.auth.deps import DocAccess, current_user, doc_access
from app.auth.service import AuthUser
from app.contracts.models import EventAccepted, MetisEvent

router = APIRouter()


@router.post("/events", status_code=202)
async def post_event(
    event: MetisEvent, user: AuthUser = Depends(current_user), access: DocAccess = Depends(doc_access)
) -> EventAccepted:
    e = event.root
    await access.require(user, e.doc_id)
    if e.type == "handwriting_block_done":
        if not e.viewport_png:
            raise HTTPException(400, "viewport_png is required for handwriting_block_done (SCOPE-v2.md 4.4)")
        blocks.put(e)
    await gate.handle(e)
    return EventAccepted()
