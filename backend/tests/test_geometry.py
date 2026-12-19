from app.agent import geometry as geo
from app.contracts.models import Rect
from app.tools.doc_source import stub_layouts

L = stub_layouts()


def test_pages_are_stacked_with_gap():
    assert [lay.canvas_y for lay in L] == [0, 902, 1804]  # 842 + 60


def test_anchor_found_case_and_punctuation_insensitive_in_canvas_coords():
    m = geo.find_anchor(L[1], "Characteristic Polynomial,")
    assert m is not None and m.occurrences == 2  # heading + body
    r = m.rects[0]
    word = next(w for w in L[1].words if w.text == "characteristic")
    assert r.x == word.x0 and r.y == word.y0
    assert L[1].canvas_y < r.y < L[1].canvas_y + L[1].height  # canvas coordinates, on page 2


def test_anchor_spanning_two_lines_gives_one_rect_per_line():
    lay = L[0]
    # find two consecutive words on different lines
    for a, b in zip(lay.words, lay.words[1:]):
        if a.block == b.block and a.line != b.line:
            break
    m = geo.find_anchor(lay, f"{a.text} {b.text}")
    assert len(m.rects) == 2


def test_occurrence_selects_and_clamps():
    m2 = geo.find_anchor(L[1], "characteristic polynomial", occurrence=2)
    m9 = geo.find_anchor(L[1], "characteristic polynomial", occurrence=9)
    assert m2.used == 2 and m9.used == 2 and m2.rects != geo.find_anchor(L[1], "characteristic polynomial").rects


def test_missing_anchor_returns_none():
    assert geo.find_anchor(L[0], "fourier transform") is None


def test_margin_placement_in_lane_and_avoids_occupied():
    lay = L[0]
    p1 = geo.place_in_margin(lay, 200, (200, 40), [])
    assert p1.x == lay.width + 40
    blocker = Rect(x=p1.x, y=p1.y, width=200, height=40)
    p2 = geo.place_in_margin(lay, 200, (200, 40), [blocker])
    assert abs(p2.y - p1.y) >= 40


def test_margin_placement_stays_within_page_vertical_range():
    lay = L[2]
    p = geo.place_in_margin(lay, lay.canvas_y + 5000, (200, 40), [])
    assert lay.canvas_y <= p.y <= lay.canvas_y + lay.height - 40


def test_wrap_fits_lane():
    text = geo.wrap_text("çok uzun bir not " * 10, "s")
    w, _ = geo.text_box(text, "s")
    assert w <= geo.MARGIN_WIDTH
