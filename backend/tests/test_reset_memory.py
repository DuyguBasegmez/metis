import asyncio
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.agent.checks import CheckRegistry
from app.agent.decision_log import DecisionLog
from app.agent.history import ConversationStore
from app.agent.hub import StreamHub
from app.agent.quizzes import KeyEntry, QuizRecord, QuizStore
from app.agent.reset import forget_cached

DOC, OTHER = "doc-a", "doc-b"


def test_forget_cached_clears_only_this_document():
    history, decisions, checks, quizzes = ConversationStore(), DecisionLog(StreamHub()), CheckRegistry(), QuizStore()
    for d in (DOC, OTHER):
        history.append(d, {"role": "user", "content": "özdeğer nedir?"})
        decisions.record(d, trigger="chat", chosen="tutor_turn")
        asyncio.run(checks.add(d, 1, [], ["x=1"], {}))
        asyncio.run(quizzes.add(QuizRecord(f"quiz-{d}", d, [], {"q1": KeyEntry("2", "T")})))
    gate = SimpleNamespace(_docs={DOC: object(), OTHER: object()})
    blocks = SimpleNamespace(_latest={DOC: object()})
    rt = SimpleNamespace(history=history, decisions=decisions, checks=checks, quizzes=quizzes, gate=gate, blocks=blocks)

    forget_cached(DOC, rt)

    assert history.messages(DOC) == [] and len(history.messages(OTHER)) == 1
    assert decisions.entries(DOC) == [] and len(decisions.entries(OTHER)) == 1
    assert {r.doc_id for r in checks._checks.values()} == {OTHER}
    assert set(quizzes._quizzes) == {f"quiz-{OTHER}"}
    assert DOC not in gate._docs and OTHER in gate._docs and DOC not in blocks._latest


def test_reset_endpoint_refuses_while_a_turn_runs(monkeypatch):
    import app.api.devtools as api
    from app.main import app

    doc = "8f14e45f-ceea-467d-a9b5-1f3e0d2a8b6c"
    called = []

    async def fake_reset(d):
        called.append(d)
        return {"messages": 3}

    monkeypatch.setattr(api, "reset_memory", fake_reset)
    client = TestClient(app)
    monkeypatch.setattr(api.turns, "is_busy", lambda d: True)
    assert client.post(f"/api/documents/{doc}/reset-memory").status_code == 409 and not called
    monkeypatch.setattr(api.turns, "is_busy", lambda d: False)
    r = client.post(f"/api/documents/{doc}/reset-memory")
    assert r.status_code == 200 and r.json()["deleted"] == {"messages": 3} and called == [doc]
