"""Auth pieces that need no database."""

import pytest
from fastapi.testclient import TestClient

from app.auth.security import (
    InvalidInput, check_password, hash_password, normalize_email, normalize_password, token_digest, verify_password,
)
from app.auth.service import LoginThrottle, TooManyAttempts
from app.csrf import _same_origin
from app.main import app


def test_email_is_normalized_and_validated():
    assert normalize_email("  Ada@Example.COM ") == "ada@example.com"
    assert normalize_email("ada.lovelace+metis@example.com") == "ada.lovelace+metis@example.com"
    assert normalize_email("öğrenci@üniversite.edu.tr") == "öğrenci@üniversite.edu.tr"
    bad = [
        "", "ada", "ada@", "@x.com", "a b@x.com", "a@b", "a@localhost", "a@b..c", "a@b.c.", ".a@b.co",
        "a..b@c.co", "a,b@c.co", '"x"<a@b.co>', "a@-b.co", "a@b_c.co", "a\x01@b.co", "x" * 65 + "@b.co",
        "a@" + "b" * 250 + ".com",
    ]
    for e in bad:
        with pytest.raises(InvalidInput):
            normalize_email(e)


def test_password_rules():
    for ok in ["kırmızı-elma-ağacı", "Tr0ub4dor&3x", "x7#" * 42 + "ab", "correct horse battery"]:
        check_password(normalize_password(ok), "ada.lovelace@example.com")
    weak = [
        "", "1234567", "y" * 129, "        ", "password", "PASSWORD1", "12345678", "87654321", "abcdefgh",
        "qwertyui", "aaaaaaaa", "abababab", "Galatasaray", "ada.lovelace@example.com", "xada.lovelace1",
    ]
    for p in weak:
        with pytest.raises(InvalidInput):
            check_password(normalize_password(p), "ada.lovelace@example.com")


def test_password_nfkc():
    assert normalize_password("c\u0327alis\u0327") == normalize_password("çaliş")
    assert normalize_password("ｐａｓｓｗｏｒｄ１") == "password1"  # full-width forms fold, then the list catches it


def test_login_throttle_counts_failures_per_account():
    t = LoginThrottle(limit=2, window=60)
    t.failed("a@x.co")
    t.check("a@x.co")
    t.failed("a@x.co")
    with pytest.raises(TooManyAttempts):
        t.check("a@x.co")
    t.check("b@x.co")  # other accounts are not affected
    t.succeeded("a@x.co")
    t.check("a@x.co")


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
