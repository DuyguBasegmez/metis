import base64

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.agent.checks import CheckRegistry
from app.agent.handwriting import cluster_lines, crop_and_number
from app.agent.hub import StreamHub
from app.agent.invariants import CommandValidator, ElementBudget, VerifiedMistakesOnly, guarded
from app.agent.turns import TurnCtx
from app.contracts.models import ChatRequest, ElementSummary, HandwritingBlockDoneEvent, Rect, Transition, VerifyResult
from app.tools.base import ToolError
from app.tools.canvas import Annotate, AnnotateInput
from app.tools.check import CheckHandwrittenWork, CheckWorkInput, HandwritingBlocks, RecheckInput, RecheckWork
from app.tools.doc_source import StubDocumentSource

DOC = "d1"
VIEW = Rect(x=0, y=0, width=1000, height=800)


def _png(w=1000, h=800) -> str:
    doc = pymupdf.open()
    page = doc.new_page(width=w, height=h)
    page.draw_rect(page.rect, fill=(1, 1, 1))
    return base64.b64encode(page.get_pixmap().tobytes("png")).decode()


PNG = _png()


def strokes(prefix="u", top=300, n_lines=3):
    out = []
    for k in range(n_lines):
        y = top + 50 * k
        out += [ElementSummary(id=f"{prefix}{k}a", type="freedraw", author="user", bbox=Rect(x=650, y=y, width=60, height=32)),
                ElementSummary(id=f"{prefix}{k}b", type="freedraw", author="user", bbox=Rect(x=720, y=y + 12, width=20, height=8))]
    return out


def ctx(elements=(), selected=(), png=PNG):
    req = ChatRequest(doc_id=DOC, visible_pages=[1], viewport=VIEW, viewport_png=png, message="kontrol eder misin",
                      elements_summary=list(elements), selected_element_ids=list(selected))
    return TurnCtx(turn_id="t", doc_id=DOC, cause="chat", goal=None, request=req, hub=StreamHub())


class FakeVision:
    def __init__(self, lines):
        self.lines, self.calls = lines, []

    async def __call__(self, png, n):
        self.calls.append(n)
        assert png[:4] == b"\x89PNG"
        return list(self.lines)[:n]


async def fake_verify(lines, kind, problem=None):
    # line 3 wrong whenever it reads x = 4; everything else equivalent; with a problem, i = 1 is checked
    ts = [Transition(i=i, status="not_equivalent" if lines[i - 1].replace(" ", "") == "x=4" else "equivalent",
                     method="symbolic") for i in range(1 if problem else 2, len(lines) + 1)]
    first = next((t.i for t in ts if t.status == "not_equivalent"), None)
    return VerifyResult(transitions=ts, first_error_line=first)


def tool(vision, checks=None, blocks=None):
    return CheckHandwrittenWork(checks or CheckRegistry(), blocks or HandwritingBlocks(), vision, fake_verify)


# ---------------------------------------------------------------- geometry

def test_cluster_lines_groups_strokes_and_short_marks():
    lines = cluster_lines([e.bbox for e in strokes()])
    assert len(lines) == 3 and lines[0].y < lines[1].y < lines[2].y


def test_cluster_lines_merges_tall_stroke():
    boxes = [Rect(x=0, y=0, width=50, height=30), Rect(x=60, y=0, width=10, height=80), Rect(x=0, y=50, width=50, height=30)]
    assert len(cluster_lines(boxes)) == 1


def test_crop_is_png_with_gutter():
    out = crop_and_number(PNG, VIEW, cluster_lines([e.bbox for e in strokes()]))
    pix = pymupdf.Pixmap(out)
    assert out[:4] == b"\x89PNG" and pix.width >= 800


# ---------------------------------------------------------------- check tool

async def test_check_reads_verifies_and_records_for_i1():
    checks = CheckRegistry()
    vision = FakeVision(["2x + 3 = 9", "2x = 6", "x = 4"])
    r = await tool(vision, checks).run(CheckWorkInput(), c := ctx(strokes()))
    assert vision.calls == [3]
    assert "WRONG STEP" in r.model_text and "first_error_line: 3" in r.model_text
    assert r.label == "3 satır kontrol edildi, 1 hata"
    rec = (await checks.get(DOC, r.evidence_ref))
    assert rec.line_status == {2: "equivalent", 3: "not_equivalent"}

    annotate = guarded(Annotate(StubDocumentSource(), checks), VerifiedMistakesOnly(checks),
                       CommandValidator(StubDocumentSource()), ElementBudget())
    ok = await annotate.run(AnnotateInput(kind="circle", severity="mistake", check_id=rec.check_id, line_idx=3), c)
    assert ok.ui_commands[0].root.severity == "mistake"
    assert ok.ui_commands[0].root.target.y > 390  # line 3 of the strokes (y ≈ 400)
    with pytest.raises(ToolError, match="correct"):
        await annotate.run(AnnotateInput(kind="circle", severity="mistake", check_id=rec.check_id, line_idx=2), c)


async def test_selection_wins_over_everything_in_view():
    sel = strokes("s", top=100, n_lines=2)
    vision = FakeVision(["a = b", "b = c", "c = d"])
    await tool(vision).run(CheckWorkInput(), ctx(strokes() + sel, selected=[e.id for e in sel]))
    assert vision.calls == [2]


async def test_latest_handwriting_block_used_when_nothing_selected():
    blocks = HandwritingBlocks()
    blk = strokes("b", top=500, n_lines=2)
    blocks.put(HandwritingBlockDoneEvent(type="handwriting_block_done", doc_id=DOC, visible_pages=[1], viewport=VIEW,
                                         viewport_png=PNG, elements_summary=blk, element_ids=[e.id for e in blk],
                                         bbox=Rect(x=650, y=500, width=100, height=90)))
    vision = FakeVision(["x = 1", "x = 1"])
    r = await tool(vision, blocks=blocks).run(CheckWorkInput(), ctx(strokes()))
    assert vision.calls == [2] and "latest handwriting" in r.model_text


async def test_no_handwriting_or_screenshot_is_a_tool_error():
    with pytest.raises(ToolError, match="No handwritten lines"):
        await tool(FakeVision([])).run(CheckWorkInput(), ctx([]))
    with pytest.raises(ToolError, match="No screenshot"):
        await tool(FakeVision([])).run(CheckWorkInput(), ctx(strokes(), png=""))


async def test_recheck_applies_correction_and_returns_new_check():
    checks = CheckRegistry()
    r = await tool(FakeVision(["2x + 3 = 9", "2x = 6", "x = 4"]), checks).run(CheckWorkInput(), c := ctx(strokes()))
    r2 = await RecheckWork(checks, fake_verify).run(
        RecheckInput(check_id=r.evidence_ref, corrections=[{"line_idx": 3, "text": "x = 3"}]), c)
    rec2 = (await checks.get(DOC, r2.evidence_ref))
    assert rec2.check_id != r.evidence_ref and rec2.transcription[2] == "x = 3"
    assert "not_equivalent" not in rec2.line_status.values()
    assert rec2.line_rects == (await checks.get(DOC, r.evidence_ref)).line_rects


async def test_problem_checks_line_one_and_survives_recheck():
    checks = CheckRegistry()
    r = await tool(FakeVision(["2x + 3 = 9", "2x = 6", "x = 4"]), checks).run(
        CheckWorkInput(problem="2x + 3 = 9"), c := ctx(strokes()))
    assert 1 in (await checks.get(DOC, r.evidence_ref)).line_status and "Problem" in r.model_text
    r2 = await RecheckWork(checks, fake_verify).run(
        RecheckInput(check_id=r.evidence_ref, corrections=[{"line_idx": 3, "text": "x = 3"}]), c)
    assert 1 in (await checks.get(DOC, r2.evidence_ref)).line_status


# ---------------------------------------------------------------- events API

def test_events_api_stores_block_and_logs_decision():
    from app.agent.runtime import blocks, decisions
    from app.main import app

    client = TestClient(app)
    base = {"doc_id": "evdoc", "visible_pages": [1], "viewport": VIEW.model_dump()}
    blk = {**base, "type": "handwriting_block_done", "element_ids": ["u1"], "bbox": VIEW.model_dump()}
    assert client.post("/api/events", json=blk).status_code == 400  # viewport_png required
    assert client.post("/api/events", json={**blk, "viewport_png": PNG}).status_code == 202
    assert blocks.latest("evdoc") is not None
    assert client.post("/api/events", json={**base, "type": "page_dwell", "page": 1, "seconds": 40}).status_code == 202
    assert [e.chosen for e in decisions.entries("evdoc")] == ["stay_silent", "stay_silent"]


# ---------------------------------------------------------------- typed solutions

def typed(text, id="t1", y=300):
    n = len(text.split("\n"))
    return ElementSummary(id=id, type="text", author="user", text=text, bbox=Rect(x=650, y=y, width=200, height=25 * n))


def test_ink_rows_split_typed_text_per_line():
    from app.agent.handwriting import ink_rows
    rows = ink_rows(typed("x^2 = 9\n\nx = 3"))
    assert [t for _, t in rows] == ["x^2 = 9", "x = 3"]
    assert rows[0][0].y == 300 and rows[1][0].y == 350 and rows[0][0].height == 25
    assert ink_rows(strokes()[0]) == [(strokes()[0].bbox, None)]


async def test_typed_solution_is_checked_per_line_without_vision():
    vision = FakeVision(["should not be used"])
    t = tool(vision)
    res = await t.run(CheckWorkInput(), ctx([typed("2x + 1 = 9\n2x = 8\nx = 4")]))
    assert vision.calls == []  # typed text is read as it is
    assert "3 lines" in res.model_text and "WRONG STEP" in res.model_text


async def test_typed_lines_as_separate_elements():
    vision = FakeVision(["?"])
    els = [typed("2x + 1 = 9", "a", 300), typed("2x = 8", "b", 350), typed("x = 4", "c", 400)]
    res = await tool(vision).run(CheckWorkInput(), ctx(els))
    assert vision.calls == [] and "3 lines" in res.model_text


async def test_mixed_typed_and_handwritten_goes_to_vision():
    vision = FakeVision(["2x + 1 = 9", "2x = 8", "x = 4"])
    els = [typed("2x + 1 = 9\n2x = 8", "a", 300), *strokes("h", top=360, n_lines=1)]
    await tool(vision).run(CheckWorkInput(), ctx(els))
    assert vision.calls == [3]
