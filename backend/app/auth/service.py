"""Owner: C. Accounts and sessions in Postgres."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import (
    check_password, hash_password, needs_rehash, new_token, normalize_email, normalize_password, token_digest,
    verify_password,
)
from app.auth.tables import SessionRow, UserRow, utcnow

SESSION_TTL = timedelta(days=7)


class EmailTaken(Exception):
    pass


class TooManyAttempts(Exception):
    def __init__(self, retry_after: int) -> None:
        self.retry_after = retry_after


class LoginThrottle:
    """Per-account brake on password guessing (the per-IP limit alone misses attacks from many IPs).

    After `limit` failed logins for one email within `window` seconds, further attempts for that
    email are refused until the oldest failure ages out. A success clears the count. In memory:
    uvicorn runs with --workers 1 (SCOPE-v2.md 4.0).
    """

    def __init__(self, limit: int = 10, window: float = 15 * 60) -> None:
        self.limit, self.window = limit, window
        self._fails: dict[str, deque[float]] = defaultdict(deque)

    def _recent(self, key: str) -> deque[float]:
        q, now = self._fails[key], time.monotonic()
        while q and q[0] <= now - self.window:
            q.popleft()
        return q

    def check(self, key: str) -> None:
        q = self._recent(key)
        if len(q) >= self.limit:
            raise TooManyAttempts(int(q[0] + self.window - time.monotonic()) + 1)

    def failed(self, key: str) -> None:
        self._recent(key).append(time.monotonic())

    def succeeded(self, key: str) -> None:
        self._fails.pop(key, None)


throttle = LoginThrottle()


@dataclass(frozen=True)
class AuthUser:
    id: str
    email: str


async def create_user(session: AsyncSession, email: str, password: str) -> AuthUser:
    email = normalize_email(email)
    password = normalize_password(password)
    check_password(password, email)
    if await session.scalar(select(UserRow.id).where(UserRow.email == email)) is not None:
        raise EmailTaken
    row = UserRow(email=email, password_hash=await hash_password(password))
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:  # two sign-ups with the same email at once
        await session.rollback()
        raise EmailTaken
    return AuthUser(row.id, row.email)


async def authenticate(session: AsyncSession, email: str, password: str) -> AuthUser | None:
    """The user for a correct email + password, else None. Raises TooManyAttempts when throttled."""
    try:
        email = normalize_email(email)
    except ValueError:
        email = ""
    key = email or "<invalid>"
    throttle.check(key)
    password = normalize_password(password)
    row = await session.scalar(select(UserRow).where(UserRow.email == email)) if email else None
    # Always run one verification, so a missing account takes as long as a wrong password.
    ok = await verify_password(row.password_hash if row else None, password)
    if not ok or row is None:
        throttle.failed(key)
        return None
    throttle.succeeded(key)
    if needs_rehash(row.password_hash):
        row.password_hash = await hash_password(password)
        await session.commit()
    return AuthUser(row.id, row.email)


async def start_session(session: AsyncSession, user: AuthUser) -> str:
    """A fresh token on every sign-in (no session fixation). Returns the token for the cookie."""
    token = new_token()
    now = utcnow()
    await session.execute(delete(SessionRow).where(SessionRow.user_id == user.id, SessionRow.expires_at <= now))
    session.add(SessionRow(id=token_digest(token), user_id=user.id, expires_at=now + SESSION_TTL))
    await session.commit()
    return token


async def user_for_token(session: AsyncSession, token: str | None) -> AuthUser | None:
    if not token or len(token) > 100:
        return None
    row = await session.execute(
        select(SessionRow, UserRow).join(UserRow, UserRow.id == SessionRow.user_id)
        .where(SessionRow.id == token_digest(token))
    )
    found = row.first()
    if found is None:
        return None
    sess, user = found
    if sess.expires_at <= utcnow():
        await session.delete(sess)
        await session.commit()
        return None
    return AuthUser(user.id, user.email)


async def end_session(session: AsyncSession, token: str | None) -> None:
    if token and len(token) <= 100:
        await session.execute(delete(SessionRow).where(SessionRow.id == token_digest(token)))
        await session.commit()
