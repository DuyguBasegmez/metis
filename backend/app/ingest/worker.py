"""Owner: C. PDF rendering worker, run as a separate process with a timeout.

Usage: python -m app.ingest.worker <source.pdf> <pages_dir> <max_pages>
Writes {pages_dir}/{n}.png (2x, 144 DPI) and prints one JSON object on stdout:
  {"title": str | null, "pages": [{"n", "width", "height", "text", "words"}]}
or {"error": "too_many_pages" | "invalid_pdf", "page_count": int?}.

Page numbers are 1-based. Word boxes are in page coordinates (points, top-left origin,
y downward), already corrected for page rotation so they match the rendered PNG.
"""

from __future__ import annotations

import json
import os
import sys

RENDER_ZOOM = 2.0  # 144 DPI, shown at 1x on the canvas (SCOPE-v2.md 4.1)


def _limit_resources() -> None:
    try:
        import resource

        mem = 1024 * 1024 * 1024  # 1 GiB
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    except (ImportError, ValueError, OSError):
        pass  # not enforced on macOS; the Docker image is Linux


def run(src: str, pages_dir: str, max_pages: int) -> dict:
    import pymupdf

    try:
        doc = pymupdf.open(src, filetype="pdf")
    except Exception:
        return {"error": "invalid_pdf"}
    if doc.needs_pass:
        return {"error": "invalid_pdf"}
    if doc.page_count == 0:
        return {"error": "invalid_pdf"}
    if doc.page_count > max_pages:
        return {"error": "too_many_pages", "page_count": doc.page_count}

    os.makedirs(pages_dir, exist_ok=True)
    pages = []
    for i, page in enumerate(doc):
        n = i + 1  # 0-based -> 1-based, only here
        rect = page.rect  # already rotated
        rot = page.rotation_matrix if page.rotation else None
        words = []
        for x0, y0, x1, y1, w, block, line, wno in page.get_text("words", sort=True):
            if rot is not None:
                r = pymupdf.Rect(x0, y0, x1, y1) * rot
                x0, y0, x1, y1 = r.x0, r.y0, r.x1, r.y1
            words.append([round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2), w, block, line, wno])
        text = page.get_text("text", sort=True)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(RENDER_ZOOM, RENDER_ZOOM), alpha=False)
        pix.save(os.path.join(pages_dir, f"{n}.png"))
        pages.append(
            {
                "n": n,
                "width": round(rect.width, 2),
                "height": round(rect.height, 2),
                "text": text.replace("\x00", ""),
                "words": words,
            }
        )
    title = (doc.metadata or {}).get("title") or None
    return {"title": title, "pages": pages}


def main() -> None:
    _limit_resources()
    src, pages_dir, max_pages = sys.argv[1], sys.argv[2], int(sys.argv[3])
    try:
        result = run(src, pages_dir, max_pages)
    except Exception as exc:  # never echo document content
        result = {"error": "invalid_pdf", "detail": type(exc).__name__}
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
