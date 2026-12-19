"""Owner: B. A one-line-per-page map of the whole document, built from page text without an LLM.

The Tutor sees the full text of the pages in view only (focus). The map is its peripheral vision:
it is given once, in the first turn of a conversation (so it stays in the cached prefix), and tells
the model which other pages hold what, so it knows when to search or read them.
"""

from __future__ import annotations

import re
from collections import Counter

from app.tools.doc_source import DocumentSource

MAX_PAGES = 200  # beyond this the map lists every page with headings only
LINE_CHARS = 110

_STOP = set(
    """
    acaba ama ancak artık aslında az bazı belki ben beri bile bir biri birkaç birşey biz bu buna bunda bundan
    bunlar bunu bunun burada çok çünkü da daha de defa diye dolayı eğer en gibi göre hem hep hepsi her hiç
    için ile ise kadar ki kim mı mi mu mü nasıl ne neden nerde nerede nereye niye o olan olarak oldu olduğu
    olduğunu olmak olur onlar onu onun öyle şey şu şuna şunu tüm ve veya ya yani yine şekilde şöyle
    sonra önce ayrıca değil değildir eder eden ederiz edilir olsun olsa iken kendi aynı başka yalnızca
    about after also among an and any are as at be been being between both but by can could does each
    for from has have how if in into is it its let may more most must not of on one only or other our
    over same should since so some such than that the their them then there these they this those
    through thus to under use used using was we were what when where which while who will with would
    you your example examples figure table chapter section page note theorem proof definition
    """.split()
)
_WORD = re.compile(r"[^\W\d_][\w'’-]{3,}", re.UNICODE)
_NUMBERED = re.compile(r"^(\d+(\.\d+)*\.?|[IVX]+\.|chapter|bölüm|ünite|section|kısım)\b", re.I)


def _is_heading(line: str) -> bool:
    words = line.split()
    if not 1 <= len(words) <= 10 or len(line) > 80 or line.endswith((".", ",", ";", ":")):
        return False
    letters = [c for c in line if c.isalpha()]
    if len(letters) < 3:
        return False
    if _NUMBERED.match(line):
        return True
    upper = sum(c.isupper() for c in letters) / len(letters)
    titled = sum(w[0].isupper() for w in words if w[0].isalpha()) / max(1, sum(w[0].isalpha() for w in words))
    return upper > 0.6 or (titled >= 0.8 and len(words) >= 2)


def page_line(n: int, text: str, top: int = 5) -> str:
    """`p.N: heading; heading | term, term, ...` for one page."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    heads = [ln for ln in lines if _is_heading(ln)][:2]
    in_heads = {w.casefold() for h in heads for w in _WORD.findall(h)}
    counts = Counter(
        w.casefold() for w in _WORD.findall(text) if w.casefold() not in _STOP and w.casefold() not in in_heads
    )
    terms = [w for w, c in counts.most_common(top * 2) if c >= 1][:top]
    head = "; ".join(heads) if heads else (lines[0][:50] if lines else "(no text)")
    line = f"p.{n}: {head}" + (f" | {', '.join(terms)}" if terms else "")
    return line[:LINE_CHARS]


class DocumentMaps:
    """Builds each document's map once per process and keeps it."""

    def __init__(self, docs: DocumentSource) -> None:
        self.docs = docs
        self._maps: dict[str, str] = {}

    async def _figures(self, doc_id: str, n: int):
        index = getattr(self.docs, "figures", None)
        if index is None:
            return []
        try:
            return await index.on_page(doc_id, n)
        except Exception:
            return []

    async def get(self, doc_id: str) -> str:
        if doc_id in self._maps:
            return self._maps[doc_id]
        count = await self.docs.page_count(doc_id)
        lines = []
        for n in range(1, count + 1):
            page = await self.docs.page_text(doc_id, n)
            if page is None:
                continue
            line = page_line(n, page.text, top=5 if count <= MAX_PAGES else 0)
            figs = await self._figures(doc_id, n)
            if figs:
                line += " | figures: " + ", ".join(f.id + (f' "{f.caption[:40]}"' if f.caption else "") for f in figs)
            lines.append(line)
        text = "\n".join(lines)
        if lines:  # an empty map (document not ready yet) is built again next time
            self._maps[doc_id] = text
        return text
