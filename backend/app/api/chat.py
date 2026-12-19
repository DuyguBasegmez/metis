"""Owner: B. POST /api/chat → 202 {turn_id}. The reply arrives on /api/stream (SCOPE-v2.md 4.3)."""

from fastapi import APIRouter, Depends, HTTPException

from app.agent.runtime import turns
from app.auth.deps import DocAccess, current_user, doc_access
from app.auth.service import AuthUser
from app.contracts.models import ChatRequest, TurnAccepted

router = APIRouter()


@router.post("/chat", status_code=202)
async def chat(
    req: ChatRequest, user: AuthUser = Depends(current_user), access: DocAccess = Depends(doc_access)
) -> TurnAccepted:
    await access.require(user, req.doc_id)
    if not req.viewport_png:
        raise HTTPException(400, "viewport_png is required for chat (SCOPE-v2.md 4.4)")
    # Queues behind a running turn for this document (chat is never dropped).
    return TurnAccepted(turn_id=turns.start(req.doc_id, "chat", request=req))
