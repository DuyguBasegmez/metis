"""Auth pieces that need no database."""

import pytest
from fastapi.testclient import TestClient

from app.auth.security import (
    InvalidInput, check_password, hash_password, normalize_email, token_digest, verify_password,
)
from app.csrf import _same_origin
from app.main import app


def test_email_is_normalized_and_validated():
    assert normalize_email("  Ada@Example.COM ") == "ada@example.com"
    for bad in ["", "ada", "ada@", "@x.com", "a b@x.com", "a@b", "x" * 250 + "@x.com"]:
        with pytest.raises(InvalidInput):
            normalize_email(bad)


def test_password_length_rules():
    check_password("12345678")
    check_password("x" * 128)
    for bad in ["", "1234567", "x" * 129]:
        with pytest.raises(InvalidInput):
            check_password(bad)


async def test_hash_is_argon2id_and_verifies():
    h = await hash_password("doğru şifre 123")
    assert h.startswith("$argon2id$") and "doğru" not in h
    assert await verify_password(h, "doğru şifre 123")
    assert not await verify_password(h, "yanlış şifre 123")
    assert not await verify_password(None, "doğru şifre 123")  # unknown account
    assert not await verify_password("not-a-hash", "x")


def test_token_digest_is_sha256_hex():
    d = token_digest("abc")
    assert len(d) == 64 and d != "abc"


def test_same_origin_rules():
    host = {"host": "group7.example.com"}
    assert _same_origin(host)  # no Origin: not a browser cross-site request
    assert _same_origin({**host, "origin": "https://group7.example.com"})
    assert not _same_origin({**host, "origin": "https://evil.example"})
    assert not _same_origin({**host, "origin": "null"})
    assert not _same_origin({**host, "sec-fetch-site": "cross-site"})


@pytest.mark.real_auth
def test_routes_need_a_session():
    c = TestClient(app, base_url="https://testserver")
    doc = "00000000-0000-0000-0000-000000000001"
    ctx = {"doc_id": doc, "visible_pages": [1], "viewport": {"x": 0, "y": 0, "width": 1, "height": 1}}
    calls = [
        c.get("/api/auth/me"), c.get("/api/documents"), c.get(f"/api/documents/{doc}"),
        c.get(f"/api/documents/{doc}/pages/1.png"), c.get(f"/api/documents/{doc}/scene"),
        c.put(f"/api/documents/{doc}/scene", json={"elements": []}), c.get(f"/api/documents/{doc}/decisions"),
        c.post("/api/chat", json={**ctx, "message": "x", "viewport_png": "x"}),
        c.post("/api/events", json={**ctx, "type": "page_dwell", "page": 1, "seconds": 1}),
        c.get(f"/api/stream?doc_id={doc}"),
        c.post("/api/documents", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}),
    ]
    assert [r.status_code for r in calls] == [401] * len(calls)
    assert calls[0].json()["error"]["code"] == "unauthorized"
    assert c.get("/api/health").status_code == 200


def test_cross_site_post_is_refused_before_the_route():
    c = TestClient(app, base_url="https://testserver")
    r = c.post("/api/auth/login", json={"email": "a@b.co", "password": "12345678"},
               headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
