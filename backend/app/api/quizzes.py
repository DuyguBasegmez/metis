"""Owner: B. POST /api/quizzes/{quiz_id}/answers → QuizResult (SCOPE-v2.md 4.3, 4.6).

Grades synchronously, stores each attempt, writes one evidence row per graded answer (I3: the
attempt id is the evidence ref), then hands the results to the trigger gate, which may start a
Tutor turn (cause "quiz"). The client does not send a separate quiz_answered event.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException

from app.agent.learning import observe
from app.agent.llm import llm_configured
from app.agent.quizzes import grade
from app.agent.runtime import gate, learner, quizzes, vision_llm
from app.auth.deps import DocAccess, current_user, doc_access
from app.auth.service import AuthUser
from app.contracts.models import QuizAnswers, QuizQuestionResult, QuizResult
from app.verifier import verify_steps

log = logging.getLogger(__name__)
router = APIRouter()


@router.post("/quizzes/{quiz_id}/answers")
async def answer_quiz(
    quiz_id: str, body: QuizAnswers, user: AuthUser = Depends(current_user), access: DocAccess = Depends(doc_access)
) -> QuizResult:
    rec = await quizzes.get(quiz_id)
    if rec is None:
        raise HTTPException(404, "Quiz not found")
    await access.require(user, rec.doc_id)
    by_id = {q.question_id: q for q in rec.questions}
    complete = vision_llm.complete if llm_configured() else None
    results, graded = [], []
    for a in body.answers:
        q = by_id.get(a.question_id)
        if q is None:
            raise HTTPException(400, f"Unknown question {a.question_id}")
        key = rec.key[q.question_id]
        g = await grade(q, key, a.answer, verify_steps, complete)
        attempt_id = await quizzes.add_attempt(rec, q.question_id, a.answer, g.correct, g.feedback)
        evidence_id = None
        if g.correct is not None:
            try:
                obs = await observe(learner, rec.doc_id, key.topic, q.page_refs, "quiz", attempt_id, g.correct,
                                    f"quiz ({key.difficulty or '?'}): {q.prompt[:120]} | answered {a.answer[:60]!r}")
                evidence_id = obs.evidence_id
            except Exception:
                log.exception("could not record quiz evidence for %s", attempt_id)
        results.append(QuizQuestionResult(question_id=q.question_id, attempt_id=attempt_id, correct=bool(g.correct),
                                          feedback=g.feedback, page_refs=q.page_refs))
        graded.append({"question_id": q.question_id, "prompt": q.prompt, "topic": key.topic, "answer": a.answer,
                       "correct": g.correct, "feedback": g.feedback, "evidence_id": evidence_id,
                       "source": f"p.{key.source_page}: {key.source_quote!r}" if key.source_quote else None})
    page = next((p for q in rec.questions for p in q.page_refs), None)
    await gate.quiz_answered(rec.doc_id, page, graded, card=body.card)
    return QuizResult(results=results)
