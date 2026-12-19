"""Owner: B. Read access to document pages for the agent.

C owns ingestion and the `pages` table. Until that lands, `StubDocumentSource` serves a small
fixture document for any doc_id, with word boxes laid out like PyMuPDF would produce them, so
the loop and the canvas tools can be exercised end to end. Swap it in app/agent/runtime.py for
a DB-backed source with the same protocol.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NamedTuple, Protocol


class Word(NamedTuple):
    """One entry of `pages.words` (SCOPE-v2.md 4.9), in page coordinates."""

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


def _layout_words(text: str, width: float) -> list[Word]:
    """Greedy line wrap with a fixed character width; one block per paragraph."""
    words: list[Word] = []
    y = _MARGIN
    for block, paragraph in enumerate(text.split("\n")):
        x, line, word_no = _MARGIN, 0, 0
        for token in paragraph.split():
            w = len(token) * _CHAR_W
            if x + w > width - _MARGIN and x > _MARGIN:
                x, y, line, word_no = _MARGIN, y + _LINE_H, line + 1, 0
            words.append(Word(x, y, x + w, y + _FONT, token, block, line, word_no))
            x += w + _CHAR_W
            word_no += 1
        y += _LINE_H * 1.6
    return words


def stub_layouts() -> list[PageLayout]:
    layouts, y = [], 0.0
    for i, text in enumerate(_FIXTURE, start=1):
        layouts.append(PageLayout(i, A4[0], A4[1], 0.0, y, _layout_words(text, A4[0])))
        y += A4[1] + PAGE_GAP
    return layouts


class StubDocumentSource:
    def __init__(self) -> None:
        self._layouts = stub_layouts()

    async def page_count(self, doc_id: str) -> int:
        return len(_FIXTURE)

    async def page_text(self, doc_id: str, n: int) -> PageText | None:
        if 1 <= n <= len(_FIXTURE):
            return PageText(n=n, text=_FIXTURE[n - 1])
        return None

    async def page_layout(self, doc_id: str, n: int) -> PageLayout | None:
        if 1 <= n <= len(self._layouts):
            return self._layouts[n - 1]
        return None

    async def layouts(self, doc_id: str) -> list[PageLayout]:
        return list(self._layouts)
