"""Owner: B (written by A, dev tool). Forget everything Metis learned about one document.

For testing and rehearsals: the conversation history, decision log, checks, quizzes and the
learner model (topics, mastery, evidence, hypotheses) of the document are deleted, in Postgres and
in the in-memory caches; the trigger gate starts over. The PDF, its pages and the saved scene (the
student's notes) are untouched. History is append-only per conversation; this does not edit it,
it starts a new conversation from empty.
"""

from __future__ import annotations

import logging

from sqlalchemy import delete, select

from app.agent.checks import CheckRow
from app.agent.pg_stores import DecisionRow, MessageRow
from app.agent.quizzes import QuizAttemptRow, QuizRow
from app.db import SessionLocal
from app.learner.tables import EvidenceRow, HypothesisRow, MasteryRow, TopicRow

log = logging.getLogger(__name__)


async def reset_memory(doc_id: str) -> dict[str, int]:
    """Deletes the document's agent memory. Returns how many rows each table lost."""
    from app.agent import runtime as rt

    counts: dict[str, int] = {}
    async with SessionLocal() as s:
        topic_ids = select(TopicRow.id).where(TopicRow.document_id == doc_id)
        quiz_ids = select(QuizRow.id).where(QuizRow.document_id == doc_id)
        for name, stmt in (
            ("hypotheses", delete(HypothesisRow).where(HypothesisRow.topic_id.in_(topic_ids))),
            ("evidence", delete(EvidenceRow).where(EvidenceRow.topic_id.in_(topic_ids))),
            ("mastery", delete(MasteryRow).where(MasteryRow.topic_id.in_(topic_ids))),
            ("topics", delete(TopicRow).where(TopicRow.document_id == doc_id)),
            ("quiz_attempts", delete(QuizAttemptRow).where(QuizAttemptRow.quiz_id.in_(quiz_ids))),
            ("quizzes", delete(QuizRow).where(QuizRow.document_id == doc_id)),
            ("checks", delete(CheckRow).where(CheckRow.document_id == doc_id)),
            ("decision_log", delete(DecisionRow).where(DecisionRow.document_id == doc_id)),
            ("messages", delete(MessageRow).where(MessageRow.document_id == doc_id)),
        ):
            counts[name] = (await s.execute(stmt.execution_options(synchronize_session=False))).rowcount or 0
        await s.commit()
    forget_cached(doc_id, rt)
    log.info("memory of %s reset: %s", doc_id, counts)
    return counts


def forget_cached(doc_id: str, rt) -> None:
    """In-memory caches: empty, and marked loaded so nothing is read back."""
    rt.history._messages[doc_id] = []
    getattr(rt.history, "_loaded", set()).add(doc_id)
    rt.decisions._records[doc_id] = []
    getattr(rt.decisions, "_loaded", set()).add(doc_id)
    for store, attr in ((rt.checks, "_checks"), (rt.quizzes, "_quizzes")):
        cache = getattr(store, attr)
        for key in [k for k, rec in cache.items() if getattr(rec, "doc_id", None) == doc_id]:
            del cache[key]
    rt.gate._docs.pop(doc_id, None)
    rt.blocks._latest.pop(doc_id, None)
