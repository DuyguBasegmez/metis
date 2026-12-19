"""Owner: C. PDF rendering worker, run as a separate process with a timeout.

Usage: python -m app.ingest.worker <source.pdf> <pages_dir> <max_pages> <clean.pdf>
Writes {pages_dir}/{n}.png (2x, 144 DPI), a sanitized copy of the PDF to <clean.pdf> when it can,
and prints one JSON object on stdout:
  {"title": str | null, "pages": [{"n", "width", "height", "text", "words"}], "guard": GuardReport}
or {"error": "too_many_pages" | "page_too_large" | "invalid_pdf", "page_count": int?}.

Page numbers are 1-based. Word boxes are in page coordinates (points, top-left origin,
y downward), already corrected for page rotation so they match the rendered PNG.

The guard (app/ingest/guard.py) runs here, per page: drop hidden text, strip invisible characters,
redact PII in the PDF before the final render, cut instruction-like passages from the text.
The process runs with no secrets in its environment and with memory, CPU and file-size limits.
"""

from __future__ import annotations

import json
import os
import sys

RENDER_ZOOM = 2.0  # 144 DPI, shown at 1x on the canvas (SCOPE-v2.md 4.1)
MAX_PAGE_SIDE_PT = 5000.0  # ~1.76 m; A0 is 3370 pt. Larger pages are render bombs, not lecture notes


def _limit_resources() -> None:
    try:
        import resource

        mem = 1024 * 1024 * 1024  # 1 GiB
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        resource.setrlimit(resource.RLIMIT_CPU, (120, 120))  # the parent's 90 s timeout comes first
        big = 200 * 1024 * 1024  # no single written file (PNG, clean PDF) above 200 MB
        resource.setrlimit(resource.RLIMIT_FSIZE, (big, big))
    except (ImportError, ValueError, OSError):
        pass  # not enforced on macOS; the Docker image is Linux


def _page(page, n: int, pages_dir: str, report) -> dict:
    import pymupdf

    from app.ingest import guard

    rot = page.rotation_matrix if page.rotation else None
    words: list[list] = []
    pdf_rects: list = []  # unrotated page coordinates, for redaction annotations
    for x0, y0, x1, y1, w, block, line, wno in page.get_text("words", sort=True):
        text, removed = guard.clean_word(w)
        report.invisible_chars += removed
        if not text:
            continue
        r = pymupdf.Rect(x0, y0, x1, y1)
        shown = r * rot if rot is not None else r
        words.append([round(shown.x0, 2), round(shown.y0, 2), round(shown.x1, 2), round(shown.y1, 2),
                      text, block, line, wno])
        pdf_rects.append(r)

    zoom = pymupdf.Matrix(RENDER_ZOOM, RENDER_ZOOM)
    pix = page.get_pixmap(matrix=zoom, alpha=False)

    visible = [i for i, w in enumerate(words) if not guard.is_hidden(pix, w[:4], pdf_rects[i].height, RENDER_ZOOM)]
    report.hidden_words += len(words) - len(visible)
    words = [words[i] for i in visible]
    pdf_rects = [pdf_rects[i] for i in visible]

    pii = guard.find_pii(words)
    if pii:
        for i in pii:
            page.add_redact_annot(pdf_rects[i], fill=(0, 0, 0))
        page.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_PIXELS,  # also blank a scanned image under an OCR text layer
            graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,  # never remove fraction bars, tables, figures
            text=pymupdf.PDF_REDACT_TEXT_REMOVE,
        )
        pix = page.get_pixmap(matrix=zoom, alpha=False)  # render again: the image shows the black boxes
        report.add_pii(pii)

    cut, passages = guard.find_injection(words, skip=set(pii))
    report.injection_passages += passages

    pix.save(os.path.join(pages_dir, f"{n}.png"))
    rect = page.rect  # already rotated
    return {
        "n": n,
        "width": round(rect.width, 2),
        "height": round(rect.height, 2),
        "text": guard.build_text(words, pii, cut),
        "words": [w for i, w in enumerate(words) if i not in pii and i not in cut],
    }


def _save_clean(doc, clean_out: str, report) -> None:
    """Scrub active content and metadata, save. Kept only if a re-scan finds nothing left."""
    import pymupdf

    from app.ingest import guard

    try:
        doc.scrub(
            attached_files=True, embedded_files=True, javascript=True, metadata=True, xml_metadata=True,
            remove_links=True, reset_fields=True, reset_responses=True, thumbnails=True,
            clean_pages=False, hidden_text=False, redactions=False,  # leave page content as rendered
        )
        guard.strip_active(doc)  # what scrub() leaves behind (catalog OpenAction, name trees, XFA)
        doc.save(clean_out, garbage=3, deflate=True)
        with pymupdf.open(clean_out) as check:
            left = guard.active_content(check)
        report.sanitized_pdf = not left
    except Exception:
        report.sanitized_pdf = False
    if not report.sanitized_pdf and os.path.exists(clean_out):
        os.remove(clean_out)


def run(src: str, pages_dir: str, max_pages: int, clean_out: str | None = None) -> dict:
    import pymupdf

    from app.ingest import guard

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
    if any(max(p.rect.width, p.rect.height) > MAX_PAGE_SIDE_PT for p in doc):
        return {"error": "page_too_large"}

    report = guard.GuardReport(active_content=guard.active_content(doc))
    title = (doc.metadata or {}).get("title") or None  # read before scrub clears the metadata

    os.makedirs(pages_dir, exist_ok=True)
    pages = [_page(page, i + 1, pages_dir, report) for i, page in enumerate(doc)]  # 0-based -> 1-based, only here

    if clean_out:
        _save_clean(doc, clean_out, report)

    if title:
        title = guard.redact_label(title)
        if guard.injection_spans(title):
            title = None  # the service falls back to the file name
    return {"title": title, "pages": pages, "guard": report.as_dict()}


def main() -> None:
    _limit_resources()
    src, pages_dir, max_pages = sys.argv[1], sys.argv[2], int(sys.argv[3])
    clean_out = sys.argv[4] if len(sys.argv) > 4 else None
    try:
        result = run(src, pages_dir, max_pages, clean_out)
    except Exception as exc:  # never echo document content
        result = {"error": "invalid_pdf", "detail": type(exc).__name__}
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
