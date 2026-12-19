"""Owner: C. Topics, BKT mastery, evidence, hypotheses (SCOPE-v2.md 4.6.1, 4.9).

Usage from B (all async):
    from app import learner
    topic_id = await learner.upsert_topic(doc_id, "Eigenvalues", [12])
    ev_id = await learner.record_evidence(topic_id, "quiz", attempt_id, correct=False)
    p = await learner.update_mastery(topic_id, correct=False)
    ids = await learner.record_hypotheses(topic_id, [{"text": "...", "prob": 0.6}], [ev_id])
    await learner.set_hypothesis_status(ids[0], "confirmed", diag_ev_id)
    model = await learner.learner_summary(doc_id)
    text = await learner.learner_brief(doc_id)   # short text for the per-turn context
Bad input raises learner.LearnerError (a ValueError): return its message to the model.
"""

from app.learner.service import (  # noqa: F401
    LearnerError,
    bkt_step,
    format_brief,
    learner_brief,
    learner_summary,
    record_evidence,
    record_hypotheses,
    set_hypothesis_status,
    topic_evidence,
    update_mastery,
    upsert_topic,
)
