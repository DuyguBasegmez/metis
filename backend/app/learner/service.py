"""Owner: C. Learner model API for B (SCOPE-v2.md 4.6.1). All functions are async.

B never writes these tables with SQL; it calls only these functions.
Each function opens its own short session, so it can be called from any tool.

Mastery is Bayesian Knowledge Tracing with fixed parameters:
  "After each graded answer we update the probability that the student knows the topic,
   allowing for a 20 % chance of guessing right and a 10 % chance of slipping."
"""

from __future__ import annotations

import uuid
from typing import Literal, TypedDict

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.contracts import EvidenceItem, Hypothesis, LearnerModel, TopicState
from app.db import SessionLocal
from app.ingest.service import iso_utc
from app.ingest.tables import utcnow
from app.learner.tables import EvidenceRow, HypothesisRow, MasteryRow, TopicRow

# BKT parameters (fixed, deterministic)
P_INIT = 0.3   # prior that the student already knows a new topic
EVIDENCE_PER_TOPIC = 5  # recent evidence shown with each topic (the "why" behind its mastery)
P_LEARN = 0.1  # chance to learn the topic between two observations
P_SLIP = 0.1   # knows it, answers wrong
P_GUESS = 0.2  # doesn't know it, answers right

EvidenceKind = Literal["quiz", "check", "diagnostic"]
HypothesisStatus = Literal["open", "confirmed", "rejected"]


class HypothesisIn(TypedDict):
    text: str
    prob: float


class LearnerError(ValueError):
    """Bad input, e.g. a write without evidence (invariant I3). Return it to the model as a tool error."""


def bkt_step(p: float, correct: bool) -> float:
    if correct:
        posterior = p * (1 - P_SLIP) / (p * (1 - P_SLIP) + (1 - p) * P_GUESS)
    else:
        posterior = p * P_SLIP / (p * P_SLIP + (1 - p) * (1 - P_GUESS))
    return posterior + (1 - posterior) * P_LEARN


def _uid(value: str, what: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise LearnerError(f"unknown {what} {value!r}")


def _clean_refs(page_refs: list[int] | None) -> list[int]:
    return sorted({int(p) for p in (page_refs or []) if int(p) >= 1})


async def upsert_topic(document_id: str, name: str, page_refs: list[int] | None = None) -> str:
    """Create the topic or merge page_refs into the existing one (same name, case-insensitive). Returns topic_id."""
    document_id = _uid(document_id, "document")
    name = " ".join((name or "").split())[:200]
    if not name:
        raise LearnerError("topic name is empty")
    key = name.lower()
    refs = _clean_refs(page_refs)
    async with SessionLocal() as s:
        stmt = insert(TopicRow).values(document_id=document_id, name=name, key=key, page_refs=refs)
        stmt = stmt.on_conflict_do_nothing(constraint="uq_topics_doc_key").returning(TopicRow.id)
        topic_id = await s.scalar(stmt)
        if topic_id is None:  # already existed: merge page refs
            topic = await s.scalar(
                select(TopicRow).where(TopicRow.document_id == document_id, TopicRow.key == key).with_for_update()
            )
            topic.page_refs = sorted(set(topic.page_refs or []) | set(refs))
            topic_id = topic.id
        await s.execute(
            insert(MasteryRow)
            .values(topic_id=topic_id, p_mastery=P_INIT, n_obs=0, updated_at=utcnow())
            .on_conflict_do_nothing(index_elements=[MasteryRow.topic_id])
        )
        await s.commit()
        return str(topic_id)


async def record_evidence(
    topic_id: str, kind: EvidenceKind, ref_id: str, correct: bool, note: str | None = None
) -> str:
    """One observation (quiz attempt, check-my-work line, diagnostic answer). Returns evidence_id."""
    topic_id = _uid(topic_id, "topic")
    if kind not in ("quiz", "check", "diagnostic"):
        raise LearnerError(f"unknown evidence kind {kind!r}")
    if not ref_id:
        raise LearnerError("evidence needs a ref_id (quiz attempt id, check id or diagnostic id)")
    async with SessionLocal() as s:
        if await s.get(TopicRow, topic_id) is None:
            raise LearnerError(f"unknown topic {topic_id}")
        row = EvidenceRow(topic_id=topic_id, kind=kind, ref_id=str(ref_id)[:100], correct=bool(correct),
                          note=(note or None) and note[:2000])
        s.add(row)
        await s.commit()
        return str(row.id)


async def update_mastery(topic_id: str, correct: bool) -> float:
    """One BKT step. Returns the new p_mastery."""
    topic_id = _uid(topic_id, "topic")
    async with SessionLocal() as s:
        m = await s.scalar(select(MasteryRow).where(MasteryRow.topic_id == topic_id).with_for_update())
        if m is None:
            if await s.get(TopicRow, topic_id) is None:
                raise LearnerError(f"unknown topic {topic_id}")
            m = MasteryRow(topic_id=topic_id, p_mastery=P_INIT, n_obs=0)
            s.add(m)
        m.p_mastery = bkt_step(m.p_mastery, bool(correct))
        m.n_obs = (m.n_obs or 0) + 1
        m.updated_at = utcnow()
        p = m.p_mastery
        await s.commit()
        return p


async def record_hypotheses(topic_id: str, hypotheses: list[HypothesisIn], evidence_ids: list[str]) -> list[str]:
    """Misconception hypotheses for a topic. Requires evidence (I3). Returns hypothesis ids."""
    topic_id = _uid(topic_id, "topic")
    evidence_ids = [_uid(e, "evidence id") for e in (evidence_ids or []) if e]
    if not evidence_ids:
        raise LearnerError("hypotheses need at least one evidence id (I3)")
    if not hypotheses:
        return []
    async with SessionLocal() as s:
        if await s.get(TopicRow, topic_id) is None:
            raise LearnerError(f"unknown topic {topic_id}")
        found = {str(f) for f in await s.scalars(select(EvidenceRow.id).where(EvidenceRow.id.in_(evidence_ids)))}
        missing = [e for e in evidence_ids if e not in found]
        if missing:
            raise LearnerError(f"unknown evidence ids: {missing}")
        rows = []
        for h in hypotheses:
            text = (h.get("text") or "").strip()
            if not text:
                continue
            prob = min(1.0, max(0.0, float(h.get("prob", 0.5))))
            rows.append(HypothesisRow(topic_id=topic_id, text=text[:1000], prob=prob, evidence_ids=evidence_ids))
        s.add_all(rows)
        await s.commit()
        return [str(r.id) for r in rows]


async def set_hypothesis_status(hypothesis_id: str, status: HypothesisStatus, evidence_id: str) -> None:
    """Confirm or reject a hypothesis after a diagnostic answer (addition to 4.6.1). Requires evidence (I3)."""
    if status not in ("open", "confirmed", "rejected"):
        raise LearnerError(f"unknown status {status!r}")
    if not evidence_id:
        raise LearnerError("a status change needs an evidence id (I3)")
    hypothesis_id = _uid(hypothesis_id, "hypothesis")
    evidence_id = _uid(evidence_id, "evidence id")
    async with SessionLocal() as s:
        h = await s.get(HypothesisRow, hypothesis_id, with_for_update=True)
        if h is None:
            raise LearnerError(f"unknown hypothesis {hypothesis_id}")
        if await s.get(EvidenceRow, evidence_id) is None:
            raise LearnerError(f"unknown evidence id {evidence_id}")
        h.status = status
        h.evidence_ids = [*(h.evidence_ids or []), str(evidence_id)]
        await s.commit()


async def learner_summary(document_id: str) -> LearnerModel:
    """All topics of a document, weakest first, with their hypotheses (most likely first)."""
    document_id = _uid(document_id, "document")
    async with SessionLocal() as s:
        rows = (
            await s.execute(
                select(TopicRow, MasteryRow)
                .outerjoin(MasteryRow, MasteryRow.topic_id == TopicRow.id)
                .where(TopicRow.document_id == document_id)
            )
        ).all()
        topic_ids = [t.id for t, _ in rows]
        hyps: dict[str, list[Hypothesis]] = {}
        if topic_ids:
            for h in await s.scalars(
                select(HypothesisRow).where(HypothesisRow.topic_id.in_(topic_ids)).order_by(HypothesisRow.prob.desc())
            ):
                hyps.setdefault(str(h.topic_id), []).append(
                    Hypothesis(id=str(h.id), text=h.text, prob=h.prob, status=h.status)
                )
        evidence: dict[str, list[EvidenceItem]] = {}
        if topic_ids:
            for e in await s.scalars(
                select(EvidenceRow).where(EvidenceRow.topic_id.in_(topic_ids)).order_by(EvidenceRow.created_at.desc())
            ):
                items = evidence.setdefault(str(e.topic_id), [])
                if len(items) < EVIDENCE_PER_TOPIC:
                    items.append(EvidenceItem(id=str(e.id), kind=e.kind, correct=e.correct, note=e.note,
                                              ts=iso_utc(e.created_at)))
    topics = [
        TopicState(
            topic_id=str(t.id), name=t.name, page_refs=list(t.page_refs or []),
            p_mastery=m.p_mastery if m else P_INIT, n_obs=m.n_obs if m else 0,
            hypotheses=hyps.get(str(t.id), []), evidence=evidence.get(str(t.id), []),
        )
        for t, m in rows
    ]
    topics.sort(key=lambda t: (t.p_mastery, -t.n_obs, t.name))
    return LearnerModel(topics=topics)


async def topic_evidence(topic_id: str, limit: int = 10) -> list[dict]:
    """Recent evidence for a topic, newest first. For "what should I study?" answers that cite evidence."""
    topic_id = _uid(topic_id, "topic")
    async with SessionLocal() as s:
        rows = await s.scalars(
            select(EvidenceRow).where(EvidenceRow.topic_id == topic_id).order_by(EvidenceRow.created_at.desc()).limit(limit)
        )
        return [
            {"evidence_id": str(e.id), "kind": e.kind, "ref_id": e.ref_id, "correct": e.correct,
             "note": e.note, "created_at": iso_utc(e.created_at)}
            for e in rows
        ]


def format_brief(model: LearnerModel, max_topics: int = 5, max_hyps: int = 2) -> str:
    """Compact plain text of a learner model for the per-turn context (stays well under ~300 tokens).

    Weakest topics first, then open hypotheses only, most likely first.
    """
    if not model.topics:
        return "Learner: no observations yet."
    lines = ["Learner (weakest first):"]
    for t in model.topics[:max_topics]:
        pages = f" p.{','.join(map(str, t.page_refs[:3]))}" if t.page_refs else ""
        lines.append(f"- {t.name[:60]}{pages}: mastery {round(t.p_mastery * 100)}% ({t.n_obs} obs)")
        open_h = [h for h in t.hypotheses if h.status == "open"][:max_hyps]
        lines += [f"  · suspect ({round(h.prob * 100)}%): {h.text[:120]}" for h in open_h]
    if len(model.topics) > max_topics:
        lines.append(f"(+{len(model.topics) - max_topics} more topics)")
    return "\n".join(lines)


async def learner_brief(document_id: str, max_topics: int = 5, max_hyps: int = 2) -> str:
    """`learner_summary` as short text for the per-turn context. See `format_brief`."""
    return format_brief(await learner_summary(document_id), max_topics, max_hyps)
