"""Owner: B. GET /api/documents/{doc_id}/decisions → DecisionLogEntry[] (SCOPE-v2.md 4.3)."""

from fastapi import APIRouter, Depends

from app.agent.runtime import decisions
from app.auth.deps import DocAccess, current_user, doc_access
from app.auth.service import AuthUser
from app.contracts.models import DecisionLogEntry

router = APIRouter()


@router.get("/documents/{doc_id}/decisions")
async def list_decisions(
    doc_id: str, user: AuthUser = Depends(current_user), access: DocAccess = Depends(doc_access)
) -> list[DecisionLogEntry]:
    doc_id = await access.require(user, doc_id)
    await decisions.load(doc_id)
    return decisions.entries(doc_id)
