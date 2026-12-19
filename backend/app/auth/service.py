"""Owner: C. Accounts and sessions in Postgres."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import (
    check_password, hash_password, needs_rehash, new_token, normalize_email, token_digest, verify_password,
)
from app.auth.tables import SessionRow, UserRow, utcnow

SESSION_TTL = timedelta(days=7)


class EmailTaken(Exception):
    pass


@dataclass(frozen=True)
class AuthUser:
    id: str
    email: str


async def create_user(session: AsyncSession, email: str, password: str) -> AuthUser:
    email = normalize_email(email)
    check_password(password)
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
    try:
        email = normalize_email(email)
    except ValueError:
        email = ""
    row = await session.scalar(select(UserRow).where(UserRow.email == email)) if email else None
    if not await verify_password(row.password_hash if row else None, password) or row is None:
        return None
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
