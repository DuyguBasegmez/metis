"""Owner: B. The agent's side of the learner model (C's API in app/learner, SCOPE-v2.md 4.6.1).

- `observe` is the only path by which the agent writes an observation: topic → evidence → mastery.
  It needs a ref_id (quiz attempt, check or diagnostic id), so every write carries evidence (I3).
- `learner_context` is what the Tutor sees about the student each turn: C's short brief, and room
  for teaching notes (pedagogical memory) in the same block.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from app import learner as learner_api

log = logging.getLogger(__name__)

Learner = Any  # the app.learner module, or a fake with the same async functions (tests)
WEAK_MASTERY = 0.5


@dataclass
class Observation:
    topic_id: str
    evidence_id: str
    p_mastery: float


async def observe(learner: Learner, doc_id: str, topic: str, pages: list[int], kind: str, ref_id: str,
                  correct: bool, note: str | None = None) -> Observation:
    """Record one piece of evidence on a topic and update its mastery (I3: ref_id is required)."""
    if not ref_id:
        raise learner_api.LearnerError("I3: an observation needs evidence (a quiz attempt, check or diagnostic id)")
    topic_id = await learner.upsert_topic(doc_id, topic, pages)
    evidence_id = await learner.record_evidence(topic_id, kind, ref_id, correct, note)
    p = await learner.update_mastery(topic_id, correct)
    return Observation(topic_id, evidence_id, p)


async def weak_topics(learner: Learner, doc_id: str, limit: int = 2) -> list[str]:
    """Names of the weakest topics with at least one observation (for the trigger gate's state)."""
    try:
        model = await learner.learner_summary(doc_id)
    except Exception:  # unknown/stub document or DB down: the gate just sees no weak topics
        return []
    return [t.name for t in model.topics if t.n_obs and t.p_mastery < WEAK_MASTERY][:limit]


async def learner_context(learner: Learner, doc_id: str, notes: list[str] | None = None) -> str:
    """The per-turn <learner> block: C's brief, then teaching notes when there are any."""
    try:
        brief = await learner.learner_brief(doc_id)
    except Exception as e:  # never fail a turn because the learner model is unavailable
        log.info("learner brief unavailable for %s: %s", doc_id, e)
        brief = "Learner: no observations yet."
    if notes:
        brief += ("\nTeaching notes (learned from this student's own reactions; follow them unless new evidence "
                  "says otherwise):\n" + "\n".join(f"- {n}" for n in notes))
    return brief


def default_learner() -> ModuleType:
    return learner_api
