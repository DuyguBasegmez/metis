"""Owner: C. DB-backed DocumentSource for the agent (B's protocol in app/tools/doc_source.py).

Pages never change after upload, so each document's pages are read once and cached in memory
(bounded: the oldest documents are dropped first). Word boxes stay in PAGE coordinates, exactly
like the protocol's Word; B's geometry adds canvas_x/canvas_y.
"""

from __future__ import annotations

import uuid
from collections import OrderedDict

from sqlalchemy import select

from app.db import SessionLocal
from app.ingest.tables import PageRow
from app.tools.doc_source import PageLayout, PageText, Word

MAX_CACHED_DOCS = 16


class PgDocumentSource:
    def __init__(self) -> None:
        self._cache: OrderedDict[str, tuple[list[PageLayout], list[PageText]]] = OrderedDict()

    async def _load(self, doc_id: str) -> tuple[list[PageLayout], list[PageText]]:
        try:
            doc_id = str(uuid.UUID(str(doc_id)))
        except ValueError:
            return [], []
        if doc_id in self._cache:
            self._cache.move_to_end(doc_id)
            return self._cache[doc_id]
        async with SessionLocal() as s:
            rows = list(await s.scalars(select(PageRow).where(PageRow.document_id == doc_id).order_by(PageRow.n)))
        layouts = [
            PageLayout(
                n=p.n, width=p.width, height=p.height, canvas_x=p.canvas_x, canvas_y=p.canvas_y,
                words=[Word(*w) for w in (p.words or [])],
            )
            for p in rows
        ]
        texts = [PageText(n=p.n, text=p.text or "") for p in rows]
        if rows:  # don't cache a miss: the upload may still be in progress
            self._cache[doc_id] = (layouts, texts)
            while len(self._cache) > MAX_CACHED_DOCS:
                self._cache.popitem(last=False)
        return layouts, texts

    async def page_count(self, doc_id: str) -> int:
        return len((await self._load(doc_id))[0])

    async def page_text(self, doc_id: str, n: int) -> PageText | None:
        texts = (await self._load(doc_id))[1]
        return texts[n - 1] if 1 <= n <= len(texts) else None

    async def page_layout(self, doc_id: str, n: int) -> PageLayout | None:
        layouts = (await self._load(doc_id))[0]
        return layouts[n - 1] if 1 <= n <= len(layouts) else None

    async def layouts(self, doc_id: str) -> list[PageLayout]:
        return list((await self._load(doc_id))[0])
