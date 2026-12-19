"""Owner: C. Documents, page images and scene (SCOPE-v2.md 4.3)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DocAccess, current_user, doc_access
from app.auth.service import AuthUser
from app.contracts import Document, DocumentSummary, Scene
from app.db import get_session
from app.ingest.service import (
    MAX_BYTES, IngestError, get_document, ingest_pdf, iso_utc, page_png_path, to_summary,
)
from app.ingest.tables import DocumentRow, SceneRow, utcnow

router = APIRouter()

MAX_SCENE_BYTES = 15 * 1024 * 1024


def _owned(user: AuthUser = Depends(current_user), access: DocAccess = Depends(doc_access)):
    """Gives routes `await owned(doc_id)`: the canonical id, or 404 if it is not the caller's document."""

    async def check(doc_id: str) -> str:
        return await access.require(user, doc_id)

    return check


@router.post("/documents", response_model=Document, status_code=201)
async def upload_document(
    file: UploadFile, session: AsyncSession = Depends(get_session), user: AuthUser = Depends(current_user)
) -> Document:
    data = await file.read(MAX_BYTES + 1)
    try:
        doc = await ingest_pdf(session, data, file.filename or "document.pdf", file.content_type, user.id)
    except IngestError as e:
        raise HTTPException(e.status, e.message)
    return await get_document(session, doc.id)


@router.get("/documents", response_model=list[DocumentSummary])
async def list_documents(
    session: AsyncSession = Depends(get_session), user: AuthUser = Depends(current_user)
) -> list[DocumentSummary]:
    rows = await session.scalars(
        select(DocumentRow).where(DocumentRow.owner_id == user.id).order_by(DocumentRow.created_at.desc())
    )
    return [to_summary(d) for d in rows]


@router.get("/documents/{doc_id}", response_model=Document)
async def read_document(doc_id: str, session: AsyncSession = Depends(get_session), owned=Depends(_owned)) -> Document:
    doc = await get_document(session, await owned(doc_id))
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


@router.get("/documents/{doc_id}/pages/{n}.png")
async def page_image(doc_id: str, n: int, owned=Depends(_owned)) -> FileResponse:
    # doc_id is a parsed UUID and n an int, so the path cannot escape DATA_DIR
    path = page_png_path(await owned(doc_id), n)
    if n < 1 or not path.is_file():
        raise HTTPException(404, "Page not found")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=86400, immutable"})


@router.get("/documents/{doc_id}/scene", response_model=Scene)
async def read_scene(doc_id: str, session: AsyncSession = Depends(get_session), owned=Depends(_owned)) -> Scene:
    doc_id = await owned(doc_id)
    row = await session.get(SceneRow, doc_id)
    if row is None:
        return Scene(elements=[], updated_at=None)
    return Scene(elements=row.elements, updated_at=iso_utc(row.updated_at))


@router.put("/documents/{doc_id}/scene")
async def write_scene(
    doc_id: str, request: Request, session: AsyncSession = Depends(get_session), owned=Depends(_owned)
) -> dict:
    doc_id = await owned(doc_id)
    body = await request.body()
    if len(body) > MAX_SCENE_BYTES:
        raise HTTPException(413, "Scene is too large")
    try:
        scene = Scene.model_validate(json.loads(body))
    except (ValueError, TypeError):
        raise HTTPException(422, "Body must be a Scene")
    # Stored as sent. Page image *files* (dataURLs) are not part of Scene; the client refetches image_url.
    elements = scene.elements
    now = utcnow()
    stmt = insert(SceneRow).values(document_id=doc_id, elements=elements, updated_at=now)
    stmt = stmt.on_conflict_do_update(
        index_elements=[SceneRow.document_id], set_={"elements": elements, "updated_at": now}
    )
    await session.execute(stmt)
    await session.commit()
    return {"updated_at": iso_utc(now)}
