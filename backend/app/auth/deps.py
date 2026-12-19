"""Owner: C. FastAPI dependencies: who is calling, and may they touch this document.

Tests replace `current_user` and `doc_access` through `app.dependency_overrides`.
"""

from __future__ import annotations

import uuid

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.service import AuthUser, user_for_token
from app.config import settings
from app.db import SessionLocal, get_session

# `__Host-` makes the browser refuse the cookie unless it is Secure, Path=/ and has no Domain, so a
# sibling subdomain cannot set or overwrite it. The prefix needs Secure, hence plain name in http dev.
SESSION_COOKIE = "__Host-metis_session" if settings.cookie_secure else "metis_session"


async def current_user(request: Request, session: AsyncSession = Depends(get_session)) -> AuthUser:
    user = await user_for_token(session, request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise HTTPException(401, "Sign in required")
    return user


class DocAccess:
    async def require(self, user: AuthUser, doc_id: str) -> str:
        """The canonical document id if `user` owns it; 404 otherwise (missing and foreign look the same)."""
        from app.ingest.tables import DocumentRow

        try:
            canonical = str(uuid.UUID(doc_id))
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(404, "Document not found")
        if canonical != doc_id:  # one spelling per document: streams and turns are keyed by this string
            raise HTTPException(404, "Document not found")
        async with SessionLocal() as s:
            owner = await s.scalar(select(DocumentRow.owner_id).where(DocumentRow.id == doc_id))
        if owner is None or str(owner) != user.id:
            raise HTTPException(404, "Document not found")
        return doc_id


_access = DocAccess()


def doc_access() -> DocAccess:
    return _access
