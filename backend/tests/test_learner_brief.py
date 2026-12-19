from app.contracts.models import Hypothesis, LearnerModel, TopicState
from app.learner import format_brief


def _topic(i: int, p: float, hyps=()) -> TopicState:
    return TopicState(topic_id=f"t{i}", name=f"Konu {i}", page_refs=[i], p_mastery=p, n_obs=i, hypotheses=list(hyps))


def test_empty():
    assert format_brief(LearnerModel(topics=[])) == "Learner: no observations yet."


def test_caps_topics_and_open_hypotheses():
    hyps = [
        Hypothesis(id="h1", text="işaret hatası", prob=0.7, status="open"),
        Hypothesis(id="h2", text="kapandı", prob=0.6, status="rejected"),
        Hypothesis(id="h3", text="kare alma", prob=0.4, status="open"),
        Hypothesis(id="h4", text="üçüncü", prob=0.2, status="open"),
    ]
    model = LearnerModel(topics=[_topic(1, 0.12, hyps)] + [_topic(i, 0.5) for i in range(2, 9)])
    text = format_brief(model)
    assert "Konu 1 p.1: mastery 12% (1 obs)" in text
    assert "işaret hatası" in text and "kare alma" in text
    assert "kapandı" not in text and "üçüncü" not in text
    assert "Konu 6" not in text and "(+3 more topics)" in text
    assert len(text) < 1200  # ~300 tokens
