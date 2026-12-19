"""Owner: B. GET /api/documents/{doc_id}/learner-model → LearnerModel (SCOPE-v2.md 4.3)."""

from fastapi import APIRouter, Depends

from app.agent.runtime import learner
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
