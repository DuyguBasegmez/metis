"""Owner: A (dev tool). POST /api/documents/{doc_id}/reset-memory: Metis forgets this document.

Used from the developer panel while testing. Only the owner can reset a document; refused while a
turn is running, so a reply cannot write into the history being cleared.
"""

from fastapi import APIRouter, Depends, HTTPException

from app.agent.reset import reset_memory
from app.agent.runtime import turns
from app.auth.deps import DocAccess, current_user, doc_access
from app.auth.service import AuthUser

router = APIRouter()


@router.post("/documents/{doc_id}/reset-memory")
async def reset_document_memory(
    doc_id: str, user: AuthUser = Depends(current_user), access: DocAccess = Depends(doc_access)
) -> dict:
    doc_id = await access.require(user, doc_id)
    if turns.is_busy(doc_id):
        raise HTTPException(409, "Metis is still answering; try again when it is done.")
    return {"ok": True, "deleted": await reset_memory(doc_id)}
