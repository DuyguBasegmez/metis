"""Owner: B. GET /api/documents/{doc_id}/learner-model → LearnerModel (SCOPE-v2.md 4.3),
GET /api/documents/{doc_id}/teaching-notes → what Metis has learned about how this student learns."""

from dataclasses import asdict

from fastapi import APIRouter, Depends

from app.agent.runtime import learner, notes
from app.auth.deps import DocAccess, current_user, doc_access
from app.auth.service import AuthUser
from app.contracts.models import LearnerModel

router = APIRouter()


@router.get("/documents/{doc_id}/learner-model")
async def learner_model(
    doc_id: str, user: AuthUser = Depends(current_user), access: DocAccess = Depends(doc_access)
) -> LearnerModel:
    await access.require(user, doc_id)
    return await learner.learner_summary(doc_id)


@router.get("/documents/{doc_id}/teaching-notes")
async def teaching_notes(
    doc_id: str, user: AuthUser = Depends(current_user), access: DocAccess = Depends(doc_access)
) -> dict:
    """The notes of this document's owner (they carry over to every document of the same student):
    {"notes": [{"id", "text", "kind": works|avoid|prefers, "evidence": [...], "updated_at"}]}"""
    await access.require(user, doc_id)
    return {"notes": [asdict(n) for n in await notes.get(doc_id)]}
