"""Owner: B. Read access to document pages for the agent.

`DbDocumentSource` reads C's `pages` table (read-only). `StubDocumentSource` serves a small
fixture document for tests. Both build word boxes with C's `canvas_words`, the one shared
PDF → canvas conversion (SCOPE-v2.md 4.1), so every coordinate here is already a canvas one.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import NamedTuple, Protocol

from sqlalchemy import text as sql

from app.ingest.service import canvas_words


class Word(NamedTuple):
    """A word box in absolute canvas coordinates."""

    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    block: int
    line: int
    word_no: int


@dataclass
class PageText:
    n: int  # 1-based
    text: str


@dataclass
class PageLayout:
    n: int  # 1-based
    width: float
    height: float
    canvas_x: float
    canvas_y: float
    words: list[Word] = field(default_factory=list)


class DocumentSource(Protocol):
    async def page_count(self, doc_id: str) -> int: ...
    async def page_text(self, doc_id: str, n: int) -> PageText | None: ...
    async def page_layout(self, doc_id: str, n: int) -> PageLayout | None: ...
    async def layouts(self, doc_id: str) -> list[PageLayout]: ...
    async def search_pages(self, doc_id: str, query: str) -> list[int]: ...


def _layout_from_row(row) -> PageLayout:
    """`row` has the attributes of C's PageRow (n, width, height, canvas_x, canvas_y, words)."""
    words = [
        Word(w.rect.x, w.rect.y, w.rect.x + w.rect.width, w.rect.y + w.rect.height, w.text, w.block, w.line, w.word_no)
        for w in canvas_words(row)
    ]
    return PageLayout(row.n, row.width, row.height, row.canvas_x, row.canvas_y, words)


def prefix_tsquery(query: str) -> str | None:
    """'zincir kuralı' → 'zincir:* & kuralı:*'. Prefix matching copes with Turkish suffixes
    (kural → kuralı, kuralını), which the 'simple' tsvector config does not stem."""
    terms = re.findall(r"\w+", query, flags=re.UNICODE)
    return " & ".join(f"{t}:*" for t in terms) or None


def _matches(text: str, query: str) -> bool:
    low, terms = text.casefold(), query.casefold().split()
    return query.casefold() in low or (bool(terms) and all(t in low for t in terms))


class _Cached:
    """Pages never change after ingest, so each document is loaded once per process."""

    def __init__(self) -> None:
        from app.agent.figures import FigureIndex

        self._layouts: dict[str, list[PageLayout]] = {}
        self._texts: dict[str, list[str]] = {}
        self.figures = FigureIndex(self)  # pictures and charts, found in the stored PDF

    async def _load(self, doc_id: str) -> tuple[list[PageLayout], list[str]]:
        raise NotImplementedError

    async def _get(self, doc_id: str) -> tuple[list[PageLayout], list[str]]:
        if doc_id not in self._layouts:
            layouts, texts = await self._load(doc_id)
            if not layouts:
                return [], []  # unknown document: don't cache, it may be uploaded later
            self._layouts[doc_id], self._texts[doc_id] = layouts, texts
        return self._layouts[doc_id], self._texts[doc_id]

    async def page_count(self, doc_id: str) -> int:
        return len((await self._get(doc_id))[0])

    async def page_text(self, doc_id: str, n: int) -> PageText | None:
        texts = (await self._get(doc_id))[1]
        return PageText(n, texts[n - 1]) if 1 <= n <= len(texts) else None

    async def page_layout(self, doc_id: str, n: int) -> PageLayout | None:
        layouts = (await self._get(doc_id))[0]
        return layouts[n - 1] if 1 <= n <= len(layouts) else None

    async def layouts(self, doc_id: str) -> list[PageLayout]:
        return list((await self._get(doc_id))[0])

    async def search_pages(self, doc_id: str, query: str) -> list[int]:
        texts = (await self._get(doc_id))[1]
        return [i for i, t in enumerate(texts, start=1) if _matches(t, query)]


class DbDocumentSource(_Cached):
    async def _load(self, doc_id: str):
        try:
            doc_id = str(uuid.UUID(doc_id))
        except ValueError:
            return [], []
        from app.db import SessionLocal
        from app.ingest.service import get_pages

        async with SessionLocal() as session:
            rows = await get_pages(session, doc_id)
        return [_layout_from_row(r) for r in rows], [r.text or "" for r in rows]

    async def search_pages(self, doc_id: str, query: str) -> list[int]:
        """Full-text search on C's `pages.tsv`; falls back to substring matching for short or odd queries."""
        try:
            doc_id = str(uuid.UUID(doc_id))
        except ValueError:
            return []
        from app.db import SessionLocal

        tsq = prefix_tsquery(query)
        if tsq is None:
            return []
        async with SessionLocal() as session:
            rows = await session.execute(
                sql("SELECT n FROM pages WHERE document_id = :d AND tsv @@ to_tsquery('simple', :q) ORDER BY n"),
                {"d": doc_id, "q": tsq},
            )
            hits = [r[0] for r in rows]
        return hits or await super().search_pages(doc_id, query)


# ------------------------------------------------------------------ test fixture

_FIXTURE = [
    "Chapter 4. Eigenvalues and Eigenvectors\n"
    "Let A be an n x n matrix. A nonzero vector v is an eigenvector of A if Av = λv for some "
    "scalar λ. The scalar λ is called the eigenvalue corresponding to v. Geometrically, A only "
    "stretches v by the factor λ and does not change its direction.",
    "4.2 The characteristic polynomial\n"
    "Av = λv can be rewritten as (A - λI)v = 0. A nonzero solution exists exactly when "
    "det(A - λI) = 0. This polynomial in λ is the characteristic polynomial of A. Example: for "
    "A = [[2, 1], [1, 2]], det(A - λI) = (2 - λ)^2 - 1 = λ^2 - 4λ + 3, so λ = 1 or λ = 3.",
    "Exercises\n"
    "1. Find the eigenvalues of [[4, 1], [2, 3]].\n"
    "2. Show that a triangular matrix has its diagonal entries as eigenvalues.\n"
    "3. Solve 2x + 3 = 9 and check your answer.",
]

A4 = (595.0, 842.0)
PAGE_GAP = 60.0  # SCOPE-v2.md 4.1
_FONT, _CHAR_W, _LINE_H, _MARGIN = 11.0, 5.5, 15.0, 72.0


def _page_words(text: str, width: float) -> list[list]:
    """Greedy line wrap with a fixed character width, as PyMuPDF-style page-coordinate rows."""
    words: list[list] = []
    y = _MARGIN
    for block, paragraph in enumerate(text.split("\n")):
        x, line, word_no = _MARGIN, 0, 0
        for token in paragraph.split():
            w = len(token) * _CHAR_W
            if x + w > width - _MARGIN and x > _MARGIN:
                x, y, line, word_no = _MARGIN, y + _LINE_H, line + 1, 0
            words.append([x, y, x + w, y + _FONT, token, block, line, word_no])
            x += w + _CHAR_W
            word_no += 1
        y += _LINE_H * 1.6
    return words


def stub_layouts() -> list[PageLayout]:
    layouts, y = [], 0.0
    for i, text in enumerate(_FIXTURE, start=1):
        row = SimpleNamespace(n=i, width=A4[0], height=A4[1], canvas_x=0.0, canvas_y=y, words=_page_words(text, A4[0]))
        layouts.append(_layout_from_row(row))
        y += A4[1] + PAGE_GAP
    return layouts


class StubDocumentSource(_Cached):
    async def _load(self, doc_id: str):
        return stub_layouts(), list(_FIXTURE)
