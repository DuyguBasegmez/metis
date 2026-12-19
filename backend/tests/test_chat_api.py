from fastapi.testclient import TestClient

from app.main import app

CTX = {"doc_id": "d1", "visible_pages": [1], "viewport": {"x": 0, "y": 0, "width": 800, "height": 600}}


def test_chat_returns_202_with_turn_id():
    with TestClient(app) as client:
        r = client.post("/api/chat", json={**CTX, "message": "explain this", "viewport_png": "iVBORw0KGgo="})
    assert r.status_code == 202
    assert r.json()["turn_id"]


def test_chat_rejects_bad_body():
    with TestClient(app) as client:
        r = client.post("/api/chat", json={"doc_id": "d1"})
    assert r.status_code == 422


def test_chat_requires_viewport_png():
    with TestClient(app) as client:
        r = client.post("/api/chat", json={**CTX, "message": "explain this"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_request"
