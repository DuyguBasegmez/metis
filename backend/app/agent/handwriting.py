"""Owner: B. Handwriting geometry for check-my-work (SCOPE-v2.md 4.8), deterministic.

- `cluster_lines`: group the student's strokes into text lines by their bboxes on the y axis and
  number them 1..n top to bottom. Line rects come from here, never from the vision model.
- `crop_and_number`: cut the handwriting out of the viewport PNG and write the line numbers in a
  left gutter, so the vision model transcribes exactly lines 1..n.
"""

from __future__ import annotations

import base64

import pymupdf

from app.contracts.models import ElementSummary, Rect

MIN_OVERLAP = 0.35  # vertical overlap (share of the shorter box) for two strokes to be one line
CROP_PAD = 16.0  # canvas units around the handwriting
GUTTER_PX = 44  # left margin for the line numbers
MAX_SIDE_PX = 1568
MIN_WIDTH_PX = 800


def _vertical_overlap(a: Rect, b: Rect) -> float:
    inter = min(a.y + a.height, b.y + b.height) - max(a.y, b.y)
    shorter = max(min(a.height, b.height), 1.0)
    return inter / shorter


def _union(a: Rect, b: Rect) -> Rect:
    x0, y0 = min(a.x, b.x), min(a.y, b.y)
    x1, y1 = max(a.x + a.width, b.x + b.width), max(a.y + a.height, b.y + b.height)
    return Rect(x=x0, y=y0, width=x1 - x0, height=y1 - y0)


def ink_rows(e: ElementSummary) -> list[tuple[Rect, str | None]]:
    """One element as rows of the student's work: a typed text element, one row per line with its text
    (Excalidraw lays text lines out at equal height); anything else, its bbox and no text."""
    if e.type != "text" or not e.text:
        return [(e.bbox, None)]
    rows = e.text.split("\n")
    h = e.bbox.height / len(rows)
    return [(Rect(x=e.bbox.x, y=e.bbox.y + i * h, width=e.bbox.width, height=h), t.strip())
            for i, t in enumerate(rows) if t.strip()]


def typed_lines(lines: list[Rect], rows: list[tuple[Rect, str | None]]) -> list[str] | None:
    """The text of every line when all of them are typed: no transcription needed. None when any line
    holds handwriting (or nothing typed), so the vision model reads the lines instead."""
    out: list[str] = []
    for line in lines:
        inside = [(r, t) for r, t in rows if line.y <= r.y + r.height / 2 <= line.y + line.height
                  and line.x <= r.x + r.width / 2 <= line.x + line.width]
        if not inside or any(t is None for _, t in inside):
            return None
        out.append(" ".join(t for _, t in sorted(inside, key=lambda rt: rt[0].x) if t))
    return out


def cluster_lines(boxes: list[Rect]) -> list[Rect]:
    """Stroke bboxes → one rect per handwritten line, top to bottom.

    Strokes are taken from top to bottom; a stroke joins the current line when it overlaps the line
    vertically by at least MIN_OVERLAP of the shorter height (so '=' or '-' join their line).
    """
    lines: list[Rect] = []
    for box in sorted(boxes, key=lambda r: (r.y + r.height / 2, r.x)):
        if lines and _vertical_overlap(lines[-1], box) >= MIN_OVERLAP:
            lines[-1] = _union(lines[-1], box)
        else:
            lines.append(box)
    # A tall stroke can make two neighbouring lines overlap; merge those as well.
    merged: list[Rect] = []
    for line in lines:
        if merged and _vertical_overlap(merged[-1], line) >= MIN_OVERLAP:
            merged[-1] = _union(merged[-1], line)
        else:
            merged.append(line)
    return merged


def crop_and_number(viewport_png_b64: str, viewport: Rect, lines: list[Rect]) -> bytes:
    """PNG of the handwriting region with line numbers 1..n in a left gutter.

    The viewport PNG shows `viewport` (canvas units), so canvas → pixel is a pure scale + offset.
    """
    src = pymupdf.open(stream=base64.b64decode(viewport_png_b64), filetype="png")
    page = src[0]
    sx = page.rect.width / viewport.width
    sy = page.rect.height / viewport.height

    def to_px(r: Rect) -> pymupdf.Rect:
        return pymupdf.Rect(
            (r.x - viewport.x) * sx, (r.y - viewport.y) * sy,
            (r.x + r.width - viewport.x) * sx, (r.y + r.height - viewport.y) * sy,
        )

    block = lines[0]
    for line in lines[1:]:
        block = _union(block, line)
    clip = to_px(Rect(x=block.x - CROP_PAD, y=block.y - CROP_PAD,
                      width=block.width + 2 * CROP_PAD, height=block.height + 2 * CROP_PAD))
    clip &= page.rect  # stay inside the screenshot
    if clip.is_empty:
        raise ValueError("handwriting is outside the viewport image")

    out = pymupdf.open()
    dst = out.new_page(width=clip.width + GUTTER_PX, height=clip.height)
    dst.draw_rect(dst.rect, color=None, fill=(1, 1, 1))
    dst.show_pdf_page(pymupdf.Rect(GUTTER_PX, 0, GUTTER_PX + clip.width, clip.height),
                      pymupdf.open("pdf", src.convert_to_pdf()), 0, clip=clip)
    for i, line in enumerate(lines, start=1):
        r = to_px(line)
        top, bottom = r.y0 - clip.y0, r.y1 - clip.y0
        mid = (top + bottom) / 2
        dst.insert_text((6, mid + 7), str(i), fontsize=18, color=(0.85, 0.1, 0.1))
        if i > 1:  # faint separator between consecutive lines
            prev = to_px(lines[i - 2]).y1 - clip.y0
            y = (prev + top) / 2
            dst.draw_line((0, y), (dst.rect.width, y), color=(0.8, 0.8, 0.8), width=0.6)

    # Render at the screenshot's own resolution, enlarge small crops (vision reads bigger text better),
    # and keep the long side within the model's limit.
    native = pymupdf.Pixmap(base64.b64decode(viewport_png_b64)).width / page.rect.width
    zoom = max(native, MIN_WIDTH_PX / dst.rect.width)
    zoom = min(zoom, MAX_SIDE_PX / max(dst.rect.width, dst.rect.height))
    return dst.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")
