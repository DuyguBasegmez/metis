"""Owner: C. POST /api/auth/signup, /login, /logout and GET /api/auth/me."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import SESSION_COOKIE, current_user
from app.auth.security import InvalidInput
from app.auth.service import (
    SESSION_TTL, AuthUser, EmailTaken, TooManyAttempts, authenticate, create_user, end_session, start_session,
)
from app.config import settings
from app.contracts import AuthRequest, User
from app.db import get_session
from app.ratelimit import client_ip

router = APIRouter(prefix="/auth")
# Audit trail without secrets: user ids and client IPs only, never emails or passwords.
log = logging.getLogger("app.auth")
NO_STORE = {"Cache-Control": "no-store"}


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, max_age=int(SESSION_TTL.total_seconds()), path="/",
        httponly=True, secure=settings.cookie_secure, samesite="lax",
    )


def _user(u: AuthUser) -> User:
    return User(id=u.id, email=u.email)


async def _new_session(request: Request, response: Response, session: AsyncSession, user: AuthUser) -> None:
    # A browser that was signed in (maybe as someone else) drops that session server-side too.
    await end_session(session, request.cookies.get(SESSION_COOKIE))
    _set_cookie(response, await start_session(session, user))
    response.headers.update(NO_STORE)


@router.post("/signup", status_code=201)
async def signup(
    body: AuthRequest, request: Request, response: Response, session: AsyncSession = Depends(get_session)
) -> User:
    try:
        user = await create_user(session, body.email, body.password)
    except InvalidInput as e:
        raise HTTPException(422, str(e))
    except EmailTaken:
        raise HTTPException(409, "Bu e-posta ile bir hesap zaten var.")
    await _new_session(request, response, session, user)
    log.info("signup user=%s ip=%s", user.id, client_ip(request))
    return _user(user)


@router.post("/login")
async def login(
    body: AuthRequest, request: Request, response: Response, session: AsyncSession = Depends(get_session)
) -> User:
    try:
        user = await authenticate(session, body.email, body.password)
    except TooManyAttempts as e:
        log.warning("login throttled ip=%s", client_ip(request))
        raise HTTPException(429, "Bu hesap için çok fazla hatalı deneme yapıldı. Biraz sonra tekrar dene.",
                            headers={"Retry-After": str(e.retry_after)})
    if user is None:
        log.info("login failed ip=%s", client_ip(request))
        raise HTTPException(401, "E-posta veya şifre hatalı.")
    await _new_session(request, response, session, user)
    log.info("login user=%s ip=%s", user.id, client_ip(request))
    return _user(user)


@router.post("/logout", status_code=204)
async def logout(request: Request, session: AsyncSession = Depends(get_session)) -> Response:
    await end_session(session, request.cookies.get(SESSION_COOKIE))
    response = Response(status_code=204, headers=NO_STORE)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=settings.cookie_secure, samesite="lax")
    return response


@router.get("/me")
async def me(response: Response, user: AuthUser = Depends(current_user)) -> User:
    response.headers.update(NO_STORE)
    return _user(user)
