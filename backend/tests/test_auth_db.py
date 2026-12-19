"""End-to-end auth against a real Postgres. Skipped unless TEST_DATABASE_URL points at a throwaway DB.

    createdb metis_test
    TEST_DATABASE_URL=postgresql+psycopg://$USER@localhost/metis_test uv run pytest tests/test_auth_db.py
"""

import asyncio
import os
from datetime import timedelta

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

pytestmark = [
    pytest.mark.real_auth,
    pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL"),
]

PASSWORD = "uzun-ve-gizli-şifre"


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module", autouse=True)
def schema():
    from app.db import Base, engine
    from app.main import app  # noqa: F401  registers every table

    async def reset():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    _run(reset())
    yield


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    monkeypatch.setattr("app.ratelimit.LIMITS", [])


def client() -> TestClient:
    from app.main import app

    return TestClient(app, base_url="https://testserver")


def signup(c: TestClient, email: str) -> dict:
    r = c.post("/api/auth/signup", json={"email": email, "password": PASSWORD})
    assert r.status_code == 201, r.text
    return r.json()


def pdf_bytes() -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Özdeğerler 2x + 3 = 7")
    return doc.tobytes()


def test_signup_sets_a_hardened_cookie_and_me_works():
    c = client()
    r = c.post("/api/auth/signup", json={"email": " Ada@Example.com ", "password": PASSWORD})
    assert r.status_code == 201 and r.json()["email"] == "ada@example.com"
    cookie = r.headers["set-cookie"].lower()
    for flag in ("metis_session=", "httponly", "secure", "samesite=lax", "path=/", "max-age=604800"):
        assert flag in cookie
    assert r.headers["cache-control"] == "no-store"
    assert c.get("/api/auth/me").json()["email"] == "ada@example.com"


def test_secrets_are_not_stored_in_clear():
    from app.auth.tables import SessionRow, UserRow
    from app.db import SessionLocal, engine

    c = client()
    signup(c, "clear@example.com")
    token = c.cookies["metis_session"]

    async def read():
        async with SessionLocal() as s:
            user = await s.scalar(select(UserRow).where(UserRow.email == "clear@example.com"))
            ids = (await s.scalars(select(SessionRow.id).where(SessionRow.user_id == user.id))).all()
        await engine.dispose()
        return user, ids

    user, ids = _run(read())
    assert user.password_hash.startswith("$argon2id$") and PASSWORD not in user.password_hash
    assert token not in ids and len(ids) == 1


def test_duplicate_email_and_bad_input():
    c = client()
    signup(c, "dup@example.com")
    r = c.post("/api/auth/signup", json={"email": "DUP@example.com", "password": PASSWORD})
    assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"
    assert c.post("/api/auth/signup", json={"email": "x@y.co", "password": "kısa"}).status_code == 422
    assert c.post("/api/auth/signup", json={"email": "not-an-email", "password": PASSWORD}).status_code == 422
    assert c.post("/api/auth/signup", json={"email": "x@y.co", "password": "x" * 129}).status_code == 422


def test_login_logout_and_session_rotation():
    c = client()
    signup(c, "bob@example.com")
    first = c.cookies["metis_session"]

    wrong = client().post("/api/auth/login", json={"email": "bob@example.com", "password": "yanlış-şifre-1"})
    unknown = client().post("/api/auth/login", json={"email": "nobody@example.com", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()  # no hint whether the account exists

    other = client()
    r = other.post("/api/auth/login", json={"email": "BOB@example.com", "password": PASSWORD})
    assert r.status_code == 200 and other.cookies["metis_session"] != first

    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401
    replay = client()
    replay.cookies.set("metis_session", first)
    assert replay.get("/api/auth/me").status_code == 401  # the old token is dead server-side
    assert other.get("/api/auth/me").status_code == 200  # other sessions survive


def test_expired_session_is_refused():
    from app.auth.security import token_digest
    from app.auth.tables import SessionRow, utcnow
    from app.db import SessionLocal, engine

    c = client()
    signup(c, "old@example.com")
    digest = token_digest(c.cookies["metis_session"])

    async def expire():
        async with SessionLocal() as s:
            await s.execute(update(SessionRow).where(SessionRow.id == digest)
                            .values(expires_at=utcnow() - timedelta(seconds=1)))
            await s.commit()
        await engine.dispose()

    _run(expire())
    assert c.get("/api/auth/me").status_code == 401


def test_documents_are_private_to_their_owner():
    alice, eve = client(), client()
    signup(alice, "alice@example.com")
    signup(eve, "eve@example.com")

    r = alice.post("/api/documents", files={"file": ("ders.pdf", pdf_bytes(), "application/pdf")})
    assert r.status_code == 201, r.text
    doc = r.json()["id"]
    png = f"/api/documents/{doc}/pages/1.png"

    assert [d["id"] for d in alice.get("/api/documents").json()] == [doc]
    assert alice.get(f"/api/documents/{doc}").status_code == 200
    page = alice.get(png)
    assert page.status_code == 200 and page.headers["cache-control"].startswith("private")
    assert alice.put(f"/api/documents/{doc}/scene", json={"elements": []}).status_code == 200
    assert alice.get(f"/api/documents/{doc}/decisions").status_code == 200

    ctx = {"doc_id": doc, "visible_pages": [1], "viewport": {"x": 0, "y": 0, "width": 1, "height": 1}}
    assert eve.get("/api/documents").json() == []
    foreign = [
        eve.get(f"/api/documents/{doc}"), eve.get(png), eve.get(f"/api/documents/{doc}/scene"),
        eve.put(f"/api/documents/{doc}/scene", json={"elements": [{"id": "x"}]}),
        eve.get(f"/api/documents/{doc}/decisions"),
        eve.post("/api/chat", json={**ctx, "message": "x", "viewport_png": "x"}),
        eve.post("/api/events", json={**ctx, "type": "page_dwell", "page": 1, "seconds": 1}),
        eve.get(f"/api/stream?doc_id={doc}"),
        eve.get(f"/api/documents/{doc.upper()}"),
    ]
    assert [x.status_code for x in foreign] == [404] * len(foreign)
    assert alice.get(f"/api/documents/{doc}/scene").json()["elements"] == []  # eve's PUT changed nothing
    # alice can't reach it through another spelling either (streams are keyed by the canonical id)
    assert alice.get(f"/api/documents/{doc.upper()}").status_code == 404


def test_documents_from_before_accounts_are_hidden():
    from app.db import engine

    async def orphan():
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO documents (id, title, filename, page_count, created_at) "
                "VALUES ('11111111-1111-1111-1111-111111111111', 'old', 'old.pdf', 1, now())"
            ))
        await engine.dispose()

    _run(orphan())
    c = client()
    signup(c, "late@example.com")
    assert c.get("/api/documents").json() == []
    assert c.get("/api/documents/11111111-1111-1111-1111-111111111111").status_code == 404


def test_login_is_rate_limited(monkeypatch):
    monkeypatch.setattr("app.ratelimit.LIMITS", [("POST", "/api/auth/login", 3, 60.0)])
    c = client()
    codes = [c.post("/api/auth/login", json={"email": "rl@example.com", "password": PASSWORD}).status_code
             for _ in range(4)]
    assert codes == [401, 401, 401, 429]
