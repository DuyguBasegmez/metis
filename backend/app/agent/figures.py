"""Owner: B. Figures (pictures and drawn charts) of a PDF page, so the Tutor can point at them.

Canvas tools target text, never raw coordinates (models are poor at pixel positions). A figure has
no words to anchor to, so here each one gets an id (`fig-3-1`) and a box, found with pymupdf in
the sanitized PDF that ingest keeps. The model names the figure, optionally one of nine regions of
it (a coarse 3x3 grid); the code computes the coordinates.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass

from app.contracts.models import Rect

MIN_SIDE = 40.0  # points; smaller pictures are icons or bullets
MAX_PAGE_SHARE = 0.85  # a picture covering the whole page is a scan or a background, not a figure
CAPTION_GAP = 40.0
_CAPTION = re.compile(r"^(şekil|sekil|figure|fig\.|grafik|resim|tablo|table|görsel|diagram|diyagram)\b", re.I)

REGIONS = {
    "top-left": (0, 0), "top": (1, 0), "top-right": (2, 0),
    "left": (0, 1), "center": (1, 1), "right": (2, 1),
    "bottom-left": (0, 2), "bottom": (1, 2), "bottom-right": (2, 2),
}


@dataclass
class Figure:
    id: str
    page: int
    rect: Rect  # canvas coordinates
    kind: str  # "picture" | "drawing"
    caption: str | None = None

    def region(self, name: str | None) -> Rect:
        if not name or name == "whole":
            return self.rect
        col, row = REGIONS[name]
        w, h = self.rect.width / 3, self.rect.height / 3
        return Rect(x=self.rect.x + col * w, y=self.rect.y + row * h, width=w, height=h)

    def describe(self) -> str:
        cap = f', caption "{self.caption}"' if self.caption else ""
        return f"{self.id} ({self.kind}{cap})"


def _overlap(a, b) -> float:
    x = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    y = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return x * y


def _boxes(page) -> list[tuple[tuple[float, float, float, float], str]]:
    """Picture and drawing boxes of one pymupdf page, in page points."""
    area = page.rect.width * page.rect.height
    out: list[tuple[tuple[float, float, float, float], str]] = []

    def keep(b, kind):
        x0, y0, x1, y1 = b
        w, h = x1 - x0, y1 - y0
        if w < MIN_SIDE or h < MIN_SIDE or w * h > MAX_PAGE_SHARE * area:
            return
        for o, _ in out:  # one figure, not a picture and its frame
            if _overlap(o, b) > 0.6 * min(w * h, (o[2] - o[0]) * (o[3] - o[1])):
                return
        out.append(((x0, y0, x1, y1), kind))

    for info in page.get_image_info():
        keep(tuple(info["bbox"]), "picture")
    try:
        clusters = page.cluster_drawings()
    except Exception:  # odd vector content: pictures are still found
        clusters = []
    for r in clusters:
        keep((r.x0, r.y0, r.x1, r.y1), "drawing")
    return sorted(out, key=lambda o: (round(o[0][1] / 20), o[0][0]))


def _caption(lines: list[tuple[float, float, float, float, str]], b) -> str | None:
    """A caption-like line just below (or above) the figure, overlapping it horizontally."""
    near = []
    for x0, y0, x1, y1, text in lines:
        if x1 < b[0] or x0 > b[2]:
            continue
        below, above = y0 - b[3], b[1] - y1
        if 0 <= below <= CAPTION_GAP or 0 <= above <= CAPTION_GAP:
            near.append((min(abs(below), abs(above)) - (100 if _CAPTION.match(text) else 0), text))
    if not near:
        return None
    return min(near)[1].strip()[:80] or None


def extract(pdf_path: str, offsets: dict[int, tuple[float, float]]) -> dict[int, list[Figure]]:
    """Figures per 1-based page. `offsets` maps page -> (canvas_x, canvas_y) (SCOPE-v2.md 4.1)."""
    import pymupdf

    out: dict[int, list[Figure]] = {}
    with pymupdf.open(pdf_path) as doc:
        for i, page in enumerate(doc):
            n = i + 1
            if n not in offsets:
                continue
            cx, cy = offsets[n]
            lines = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(s["text"] for s in line["spans"]).strip()
                    if text:
                        lines.append((*line["bbox"], text))
            figs = []
            for k, (b, kind) in enumerate(_boxes(page), 1):
                rect = Rect(x=cx + b[0], y=cy + b[1], width=b[2] - b[0], height=b[3] - b[1])
                figs.append(Figure(f"fig-{n}-{k}", n, rect, kind, _caption(lines, b)))
            if figs:
                out[n] = figs
    return out


class FigureIndex:
    """Figures of each document, found once per process from the stored PDF."""

    def __init__(self, docs) -> None:
        self.docs = docs
        self._figs: dict[str, dict[int, list[Figure]]] = {}

    def put(self, doc_id: str, figures: dict[int, list[Figure]]) -> None:  # tests
        self._figs[doc_id] = figures

    async def _load(self, doc_id: str) -> dict[int, list[Figure]]:
        from app.ingest.service import doc_dir

        path = doc_dir(doc_id) / "source.pdf"  # ingest keeps only the sanitized copy under this name
        if not path.is_file():
            return {}
        offsets = {lay.n: (lay.canvas_x, lay.canvas_y) for lay in await self.docs.layouts(doc_id)}
        if not offsets:
            return {}
        return await asyncio.to_thread(extract, str(path), offsets)

    async def all(self, doc_id: str) -> dict[int, list[Figure]]:
        if doc_id not in self._figs:
            try:
                self._figs[doc_id] = await self._load(doc_id)
            except Exception:  # figures help; a turn never fails for them
                import logging

                logging.getLogger(__name__).exception("could not read the figures of %s", doc_id)
                return {}
        return self._figs[doc_id]

    async def on_page(self, doc_id: str, n: int) -> list[Figure]:
        return (await self.all(doc_id)).get(n, [])

    async def get(self, doc_id: str, fig_id: str) -> Figure | None:
        for figs in (await self.all(doc_id)).values():
            for f in figs:
                if f.id == fig_id:
                    return f
        return None
