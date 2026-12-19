"""Owner: B. GET /api/documents/{doc_id}/decisions → DecisionLogEntry[] (SCOPE-v2.md 4.3)."""

from fastapi import APIRouter

from app.agent.runtime import decisions
from app.contracts.models import DecisionLogEntry

router = APIRouter()


@router.get("/documents/{doc_id}/decisions")
async def list_decisions(doc_id: str) -> list[DecisionLogEntry]:
    await decisions.load(doc_id)
    return decisions.entries(doc_id)
