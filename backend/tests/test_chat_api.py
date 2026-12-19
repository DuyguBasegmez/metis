from fastapi.testclient import TestClient

from app.main import app

# Not used as a context manager on purpose: that would run the lifespan, which needs Postgres.
client = TestClient(app)

CTX = {"doc_id": "d1", "visible_pages": [1], "viewport": {"x": 0, "y": 0, "width": 800, "height": 600}}


def test_chat_returns_202_with_turn_id():
    r = client.post("/api/chat", json={**CTX, "message": "explain this", "viewport_png": "iVBORw0KGgo="})
    assert r.status_code == 202
    assert r.json()["turn_id"]


def test_chat_rejects_bad_body():
    r = client.post("/api/chat", json={"doc_id": "d1"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid"


def test_chat_requires_viewport_png():
    r = client.post("/api/chat", json={**CTX, "message": "explain this"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_request"
