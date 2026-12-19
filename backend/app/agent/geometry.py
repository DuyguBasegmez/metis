"""Owner: B. Deterministic geometry: anchor text → rects, margin placement, canvas extents.

All outputs are absolute canvas coordinates (SCOPE-v2.md 4.1). The model never supplies raw
coordinates; it names text, elements or pages and this module resolves them. When something
cannot be resolved the caller raises a ToolError: we never guess a position.
"""

from __future__ import annotations

import re
import textwrap
import unicodedata
from dataclasses import dataclass

from app.contracts.models import Point, Rect
from app.tools.doc_source import PageLayout

MARGIN_GAP = 40.0  # lane starts 40 units right of the page
MARGIN_WIDTH = 400.0  # lane is 400 units wide
EXTENT_SLACK = 600.0  # validator tolerance around the document's canvas extents

# Handwriting-font metrics used to size notes before the frontend renders them.
TEXT_SIZES = {"s": 16.0, "m": 20.0, "l": 28.0}
CHAR_W, LINE_H = 0.6, 1.25  # × font size


# ------------------------------------------------------------------ anchors

_EDGE_PUNCT = re.compile(r"^[^\w]+|[^\w]+$", re.UNICODE)


def _norm(token: str) -> str:
    token = unicodedata.normalize("NFKC", token).casefold()
    return _EDGE_PUNCT.sub("", token) or token


@dataclass
class AnchorMatch:
    rects: list[Rect]  # one per text line
    occurrences: int  # how many times the anchor occurs on the page
    used: int  # 1-based occurrence that `rects` belongs to


def find_anchor(layout: PageLayout, anchor: str, occurrence: int = 1) -> AnchorMatch | None:
    """Find `anchor` as a word sequence on the page (case/punctuation-insensitive)."""
    needle = [_norm(t) for t in anchor.split() if _norm(t)]
    if not needle:
        return None
    hay = [_norm(w.text) for w in layout.words]
    starts = [i for i in range(len(hay) - len(needle) + 1) if hay[i : i + len(needle)] == needle]
    if not starts:
        return None
    used = min(max(occurrence, 1), len(starts))
    words = layout.words[starts[used - 1] : starts[used - 1] + len(needle)]

    lines: dict[tuple[int, int], list] = {}
    for w in words:
        lines.setdefault((w.block, w.line), []).append(w)
    rects = []
    for ws in lines.values():
        x0, y0 = min(w.x0 for w in ws), min(w.y0 for w in ws)
        x1, y1 = max(w.x1 for w in ws), max(w.y1 for w in ws)
        rects.append(Rect(x=x0, y=y0, width=x1 - x0, height=y1 - y0))  # words are canvas coordinates
    return AnchorMatch(rects=rects, occurrences=len(starts), used=used)


def union(rects: list[Rect]) -> Rect:
    x0, y0 = min(r.x for r in rects), min(r.y for r in rects)
    x1, y1 = max(r.x + r.width for r in rects), max(r.y + r.height for r in rects)
    return Rect(x=x0, y=y0, width=x1 - x0, height=y1 - y0)


def pad(r: Rect, d: float) -> Rect:
    return Rect(x=r.x - d, y=r.y - d, width=r.width + 2 * d, height=r.height + 2 * d)


def page_rect(layout: PageLayout) -> Rect:
    return Rect(x=layout.canvas_x, y=layout.canvas_y, width=layout.width, height=layout.height)


def view_rect(layout: PageLayout, focus: Rect | None = None) -> Rect:
    """What pan_to should show: the page plus its margin lane, or a band around `focus`."""
    x, w = layout.canvas_x - 20, layout.width + MARGIN_GAP + MARGIN_WIDTH + 40
    if focus is None:
        return Rect(x=x, y=layout.canvas_y - 20, width=w, height=layout.height + 40)
    h = 0.6 * w  # landscape band centred on the focus
    cy = focus.y + focus.height / 2
    return Rect(x=x, y=cy - h / 2, width=w, height=h)


# ------------------------------------------------------------------ text & margin lane


def wrap_text(text: str, size: str) -> str:
    """Wrap so the text fits the margin lane at this size; keeps the model's own line breaks."""
    max_chars = int(MARGIN_WIDTH / (TEXT_SIZES[size] * CHAR_W))
    return "\n".join(textwrap.fill(line, max_chars) or "" for line in text.split("\n"))


def text_box(text: str, size: str) -> tuple[float, float]:
    lines = text.split("\n")
    fs = TEXT_SIZES[size]
    return max(len(line) for line in lines) * fs * CHAR_W, len(lines) * fs * LINE_H


def _overlaps(a: Rect, b: Rect) -> bool:
    return a.x < b.x + b.width and b.x < a.x + a.width and a.y < b.y + b.height and b.y < a.y + a.height


def place_in_margin(
    layout: PageLayout, near_y: float, box: tuple[float, float], occupied: list[Rect], step: float = 10.0
) -> Point:
    """Top-left for a box in the page's margin lane, as close to `near_y` as possible
    without overlapping `occupied`. Searches down first, then up; falls back to `near_y`."""
    w, h = box
    x = layout.canvas_x + layout.width + MARGIN_GAP
    top, bottom = layout.canvas_y, layout.canvas_y + layout.height - h
    start = min(max(near_y - h / 2, top), bottom)
    lane_hits = [r for r in occupied if r.x < x + MARGIN_WIDTH and r.x + r.width > x]
    for k in range(int(layout.height / step) + 1):
        for y in (start + k * step, start - k * step):
            if top <= y <= bottom:
                cand = pad(Rect(x=x, y=y, width=w, height=h), 4)
                if not any(_overlaps(cand, r) for r in lane_hits):
                    return Point(x=x, y=y)
    return Point(x=x, y=start)


# ------------------------------------------------------------------ extents


def canvas_extents(layouts: list[PageLayout]) -> Rect:
    """Pages plus margin lanes, with slack. The command validator rejects anything outside."""
    if not layouts:
        raise ValueError("document has no pages")
    x0 = min(lay.canvas_x for lay in layouts) - EXTENT_SLACK
    y0 = min(lay.canvas_y for lay in layouts) - EXTENT_SLACK
    x1 = max(lay.canvas_x + lay.width for lay in layouts) + MARGIN_GAP + MARGIN_WIDTH + EXTENT_SLACK
    y1 = max(lay.canvas_y + lay.height for lay in layouts) + EXTENT_SLACK
    return Rect(x=x0, y=y0, width=x1 - x0, height=y1 - y0)


def inside(r: Rect | Point, ext: Rect) -> bool:
    w = getattr(r, "width", 0.0)
    h = getattr(r, "height", 0.0)
    return ext.x <= r.x and ext.y <= r.y and r.x + w <= ext.x + ext.width and r.y + h <= ext.y + ext.height
