"""Owner: C. POST /api/auth/signup, /login, /logout and GET /api/auth/me."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import SESSION_COOKIE, current_user
from app.auth.security import InvalidInput
from app.auth.service import (
    SESSION_TTL, AuthUser, EmailTaken, authenticate, create_user, end_session, start_session,
)
from app.config import settings
from app.contracts import AuthRequest, User
from app.db import get_session

router = APIRouter(prefix="/auth")


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, max_age=int(SESSION_TTL.total_seconds()), path="/",
        httponly=True, secure=settings.cookie_secure, samesite="lax",
    )


def _user(u: AuthUser) -> User:
    return User(id=u.id, email=u.email)


@router.post("/signup", status_code=201)
async def signup(body: AuthRequest, response: Response, session: AsyncSession = Depends(get_session)) -> User:
    try:
        user = await create_user(session, body.email, body.password)
    except InvalidInput as e:
        raise HTTPException(422, str(e))
    except EmailTaken:
        raise HTTPException(409, "Bu e-posta ile bir hesap zaten var.")
    _set_cookie(response, await start_session(session, user))
    response.headers["Cache-Control"] = "no-store"
    return _user(user)


@router.post("/login")
async def login(body: AuthRequest, response: Response, session: AsyncSession = Depends(get_session)) -> User:
    user = await authenticate(session, body.email, body.password)
    if user is None:
        raise HTTPException(401, "E-posta veya şifre hatalı.")
    _set_cookie(response, await start_session(session, user))
    response.headers["Cache-Control"] = "no-store"
    return _user(user)


@router.post("/logout", status_code=204)
async def logout(request: Request, session: AsyncSession = Depends(get_session)) -> Response:
    await end_session(session, request.cookies.get(SESSION_COOKIE))
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=settings.cookie_secure, samesite="lax")
    return response


@router.get("/me")
async def me(response: Response, user: AuthUser = Depends(current_user)) -> User:
    response.headers["Cache-Control"] = "no-store"
    return _user(user)
