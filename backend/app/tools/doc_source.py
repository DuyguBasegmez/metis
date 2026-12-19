"""Owner: B. Read access to document pages for the agent.

C owns ingestion and the `pages` table. Until that lands, `StubDocumentSource` serves a tiny
fixture document for any doc_id so the loop can be exercised end to end. Swap it in
app/agent/runtime.py for a DB-backed source with the same protocol.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class PageText:
    n: int  # 1-based
    text: str


class DocumentSource(Protocol):
    async def page_count(self, doc_id: str) -> int: ...
    async def page_text(self, doc_id: str, n: int) -> PageText | None: ...


_FIXTURE = [
    "Chapter 4. Eigenvalues and Eigenvectors\n\n"
    "Let A be an n x n matrix. A nonzero vector v is an eigenvector of A if Av = λv for some "
    "scalar λ. The scalar λ is called the eigenvalue corresponding to v. Geometrically, A only "
    "stretches v by the factor λ and does not change its direction.",
    "4.2 The characteristic polynomial\n\n"
    "Av = λv can be rewritten as (A - λI)v = 0. A nonzero solution exists exactly when "
    "det(A - λI) = 0. This polynomial in λ is the characteristic polynomial of A. Example: for "
    "A = [[2, 1], [1, 2]], det(A - λI) = (2 - λ)^2 - 1 = λ^2 - 4λ + 3, so λ = 1 or λ = 3.",
    "Exercises\n\n"
    "1. Find the eigenvalues of [[4, 1], [2, 3]].\n"
    "2. Show that a triangular matrix has its diagonal entries as eigenvalues.\n"
    "3. Solve 2x + 3 = 9 and check your answer.",
]


class StubDocumentSource:
    async def page_count(self, doc_id: str) -> int:
        return len(_FIXTURE)

    async def page_text(self, doc_id: str, n: int) -> PageText | None:
        if 1 <= n <= len(_FIXTURE):
            return PageText(n=n, text=_FIXTURE[n - 1])
        return None
