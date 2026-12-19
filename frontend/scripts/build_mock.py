"""Build the frontend mock document from a generated sample PDF.

Produces, in frontend/public/mock/:
  sample.pdf          the source PDF (Turkish lecture notes, 2 pages)
  document.json       a `Document` exactly as GET /api/documents/{id} would return it
  pages/{n}.png       2x renders, as GET /api/documents/{id}/pages/{n}.png would return them
  words.json          every word with its ABSOLUTE canvas rect, for building mock streams

Layout and coordinates follow SCOPE-v2.md 4.1 (1 unit = 1 PDF point, pages stacked with a 60 gap).

Run from frontend/:  uv run --project ../backend python scripts/build_mock.py
"""

import json
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parent.parent / "public" / "mock"
DOC_ID = "mock-doc"
GAP = 60
FONT = "C:/Windows/Fonts/arial.ttf"  # needs Turkish glyphs (ş, ğ, ı); only used when regenerating

PAGES = [
    [
        ("Lineer Cebir — Ders 7: Özdeğerler ve Özvektörler", 16),
        ("", 11),
        ("Tanım. A bir n×n matris olsun. Sıfırdan farklı bir v vektörü için", 11),
        ("A v = λ v eşitliği sağlanıyorsa, λ sayısına A matrisinin bir özdeğeri,", 11),
        ("v vektörüne de λ özdeğerine karşılık gelen özvektör denir.", 11),
        ("", 11),
        ("Sezgi. Özvektör, A dönüşümü altında yönü değişmeyen vektördür;", 11),
        ("özdeğer ise bu vektörün ne kadar uzatıldığını ya da kısaltıldığını gösterir.", 11),
        ("", 11),
        ("Karakteristik denklem. A v = λ v ifadesini (A − λI) v = 0 olarak yazarız.", 11),
        ("Sıfırdan farklı bir çözüm olması için det(A − λI) = 0 olmalıdır.", 11),
        ("Bu denkleme karakteristik denklem denir.", 11),
        ("", 11),
        ("Örnek 1. A = [[2, 1], [1, 2]] matrisinin özdeğerlerini bulalım.", 11),
        ("det(A − λI) = (2 − λ)^2 − 1 = λ^2 − 4λ + 3 = 0", 11),
        ("(λ − 1)(λ − 3) = 0, yani λ1 = 1 ve λ2 = 3", 11),
    ],
    [
        ("Alıştırmalar", 16),
        ("", 11),
        ("Soru 1. x^2 − 5x + 6 = 0 denklemini çözünüz.", 11),
        ("", 11),
        ("Soru 2. B = [[4, 1], [2, 3]] matrisinin karakteristik denklemini yazınız", 11),
        ("ve özdeğerlerini bulunuz.", 11),
        ("", 11),
        ("Soru 3. Bir matrisin özdeğerlerinin toplamı neden izine (trace) eşittir?", 11),
        ("Örnek 1 üzerinden kontrol ediniz.", 11),
        ("", 11),
        ("İpucu. 2×2 bir matris için karakteristik denklem", 11),
        ("λ^2 − (iz) λ + det = 0 biçimindedir.", 11),
    ],
]


def build_pdf(path: Path) -> None:
    doc = pymupdf.open()
    for lines in PAGES:
        page = doc.new_page(width=595, height=842)  # A4
        page.insert_font(fontname="arial", fontfile=FONT)
        y = 80
        for text, size in lines:
            if text:
                page.insert_text((60, y), text, fontname="arial", fontsize=size)
            y += size * 1.9
    doc.subset_fonts()
    doc.save(path, garbage=4, deflate=True)


def main() -> None:
    (OUT / "pages").mkdir(parents=True, exist_ok=True)
    pdf_path = OUT / "sample.pdf"
    build_pdf(pdf_path)

    doc = pymupdf.open(pdf_path)
    pages, words = [], []
    canvas_y = 0.0
    for i, page in enumerate(doc):
        n = i + 1
        w, h = page.rect.width, page.rect.height
        page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).save(OUT / "pages" / f"{n}.png")
        pages.append(
            {"n": n, "width": w, "height": h, "canvas_x": 0.0, "canvas_y": canvas_y,
             "image_url": f"/mock/pages/{n}.png"}
        )
        for x0, y0, x1, y1, text, *_ in page.get_text("words"):
            words.append({"page": n, "text": text,
                          "rect": {"x": round(x0, 2), "y": round(canvas_y + y0, 2),
                                   "width": round(x1 - x0, 2), "height": round(y1 - y0, 2)}})
        canvas_y += h + GAP

    document = {"id": DOC_ID, "title": "Lineer Cebir — Ders 7 (mock)", "page_count": len(pages),
                "created_at": "2026-12-19T00:00:00Z", "pages": pages}
    (OUT / "document.json").write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "words.json").write_text(json.dumps(words, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(pages)} pages, {len(words)} words -> {OUT}")


if __name__ == "__main__":
    main()
