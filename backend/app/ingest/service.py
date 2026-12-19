"""Owner: C. Upload -> files on disk + rows in documents/pages (SCOPE-v2.md 4.1, 4.9, 8)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import uuid
from dataclasses import dataclass
from datetime import timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.contracts import Document, DocumentSummary, Page, Rect
from app.ingest.guard import redact_label
from app.ingest.tables import DocumentRow, PageRow

log = logging.getLogger(__name__)

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 40
PAGE_GAP = 60.0
RENDER_TIMEOUT_S = 90.0


class IngestError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def doc_dir(doc_id: str) -> Path:
    return Path(settings.data_dir).resolve() / doc_id


def page_png_path(doc_id: str, n: int) -> Path:
    return doc_dir(doc_id) / "pages" / f"{n}.png"


def layout(heights: list[float]) -> list[float]:
    """canvas_y per page: stacked at x=0 with a 60-unit gap (SCOPE-v2.md 4.1)."""
    ys, y = [], 0.0
    for h in heights:
        ys.append(y)
        y += h + PAGE_GAP
    return ys


def check_pdf_bytes(data: bytes, content_type: str | None) -> None:
    if content_type not in (None, "", "application/pdf", "application/x-pdf", "application/octet-stream"):
        raise IngestError(400, "Only PDF files are accepted")
    if len(data) > MAX_BYTES:
        raise IngestError(413, "PDF is larger than 20 MB")
    # magic bytes: %PDF- within the first 1 KB (some writers put junk before the header)
    if b"%PDF-" not in data[:1024]:
        raise IngestError(400, "File is not a PDF")


def _worker_env() -> dict[str, str]:
    """The parser handles untrusted bytes: give it no API keys, no DATABASE_URL, nothing to steal."""
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8", "HOME": "/tmp",
            "PYTHONDONTWRITEBYTECODE": "1"}


async def _render(src: Path, pages_dir: Path, clean: Path) -> dict:
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "app.ingest.worker", str(src), str(pages_dir), str(MAX_PAGES), str(clean),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        cwd=str(Path(__file__).resolve().parents[2]),
        env=_worker_env(),
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), RENDER_TIMEOUT_S)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise IngestError(422, "PDF took too long to process")
    try:
        return json.loads(out or b"{}")
    except json.JSONDecodeError:
        raise IngestError(422, "Could not read this PDF")


async def ingest_pdf(
    session: AsyncSession, data: bytes, filename: str, content_type: str | None, owner_id: str
) -> DocumentRow:
    check_pdf_bytes(data, content_type)
    doc_id = str(uuid.uuid4())
    base = doc_dir(doc_id)
    base.mkdir(parents=True, exist_ok=False)
    try:
        src = base / "source.pdf"
        src.write_bytes(data)
        clean = base / "clean.pdf"
        result = await _render(src, base / "pages", clean)
        if result.get("error") == "too_many_pages":
            raise IngestError(413, f"PDF has {result.get('page_count')} pages; the limit is {MAX_PAGES}")
        if result.get("error") == "page_too_large":
            raise IngestError(413, "PDF has a page that is too large")
        if "error" in result or not result.get("pages"):
            raise IngestError(422, "Could not read this PDF")

        # Keep only the sanitized copy (PII redacted, active content scrubbed); never the raw upload.
        if clean.is_file():
            clean.replace(src)
        else:
            src.unlink(missing_ok=True)
        report = result.get("guard") or {}
        log.info("ingest %s guard=%s", doc_id, json.dumps(report, sort_keys=True))  # counts only, no content

        safe_name = redact_label(os.path.basename(filename or "document.pdf"))[:300] or "document.pdf"
        title = (result.get("title") or "").strip() or Path(safe_name).stem or "Untitled"
        pages = result["pages"]
        ys = layout([p["height"] for p in pages])

        doc = DocumentRow(
            id=doc_id, title=title[:300], filename=safe_name, page_count=len(pages), owner_id=owner_id, guard=report
        )
        session.add(doc)
        await session.flush()  # documents row must exist before pages (FK)
        for p, y in zip(pages, ys):
            session.add(
                PageRow(
                    document_id=doc_id, n=p["n"], width=p["width"], height=p["height"],
                    canvas_x=0.0, canvas_y=y, text=p["text"], words=p["words"],
                )
            )
        await session.commit()
        return doc
    except BaseException:
        await session.rollback()
        shutil.rmtree(base, ignore_errors=True)
        raise


# ---------------------------------------------------------------- reads (also used by B)


def iso_utc(dt) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def to_summary(doc: DocumentRow) -> DocumentSummary:
    return DocumentSummary(id=doc.id, title=doc.title, page_count=doc.page_count, created_at=iso_utc(doc.created_at))


async def get_pages(session: AsyncSession, doc_id: str) -> list[PageRow]:
    rows = await session.scalars(select(PageRow).where(PageRow.document_id == doc_id).order_by(PageRow.n))
    return list(rows)


async def get_document(session: AsyncSession, doc_id: str) -> Document | None:
    doc = await session.get(DocumentRow, doc_id)
    if doc is None:
        return None
    pages = await get_pages(session, doc_id)
    return Document(
        **to_summary(doc).model_dump(),
        pages=[
            Page(
                n=p.n, width=p.width, height=p.height, canvas_x=p.canvas_x, canvas_y=p.canvas_y,
                image_url=f"/api/documents/{doc_id}/pages/{p.n}.png",
            )
            for p in pages
        ],
    )


@dataclass
class CanvasWord:
    """A word with its box in ABSOLUTE canvas coordinates (SCOPE-v2.md 4.1)."""

    text: str
    rect: Rect
    page: int
    block: int
    line: int
    word_no: int


def canvas_words(page: PageRow) -> list[CanvasWord]:
    """The one shared PDF -> canvas conversion. Use this instead of doing the math elsewhere."""
    out = []
    for x0, y0, x1, y1, w, block, line, wno in page.words:
        out.append(
            CanvasWord(
                text=w,
                rect=Rect(x=page.canvas_x + x0, y=page.canvas_y + y0, width=x1 - x0, height=y1 - y0),
                page=page.n, block=block, line=line, word_no=wno,
            )
        )
    return out


def page_rect(page: PageRow) -> Rect:
    return Rect(x=page.canvas_x, y=page.canvas_y, width=page.width, height=page.height)
