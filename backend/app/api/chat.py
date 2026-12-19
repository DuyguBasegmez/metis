"""Owner: B. POST /api/chat → 202 {turn_id}. The reply arrives on /api/stream (SCOPE-v2.md 4.3)."""

from fastapi import APIRouter

from app.agent.runtime import turns
from app.contracts.models import ChatRequest, TurnAccepted

router = APIRouter()


@router.post("/chat", status_code=202)
async def chat(req: ChatRequest) -> TurnAccepted:
    # Queues behind a running turn for this document (chat is never dropped).
    return TurnAccepted(turn_id=turns.start(req.doc_id, "chat", request=req))
