import pytest

from app.agent.checks import CheckRegistry
from app.agent.hub import StreamHub
from app.agent.invariants import CommandValidator, ElementBudget, VerifiedMistakesOnly, guarded
from app.agent.turns import TurnCtx
from app.contracts.models import ChatRequest, ElementSummary, Rect
from app.tools.base import ToolError
from app.tools.canvas import (
    Annotate, AnnotateInput, Erase, EraseInput, Highlight, HighlightInput, PanTo, PanToInput, WriteText,
    WriteTextInput,
)
from app.tools.doc_source import StubDocumentSource

DOC = "d1"
docs = StubDocumentSource()


def ctx(elements=()):
    req = ChatRequest(doc_id=DOC, visible_pages=[1], viewport=Rect(x=0, y=0, width=800, height=600),
                      viewport_png="x", message="m", elements_summary=list(elements))
    return TurnCtx(turn_id="t", doc_id=DOC, cause="chat", goal=None, request=req, hub=StreamHub())


def canvas(tool, checks=None, limit=25):
    guards = [CommandValidator(docs), ElementBudget(limit)]
    if checks is not None:
        guards.insert(0, VerifiedMistakesOnly(checks))
    return guarded(tool, *guards)


async def test_highlight_resolves_anchor_and_reports_ids():
    r = await canvas(Highlight(docs)).run(HighlightInput(page=2, anchor_text="det(A - λI) = 0"), c := ctx())
    cmd = r.ui_commands[0].root
    assert cmd.cmd == "highlight" and len(cmd.ids) == len(cmd.rects) >= 1
    assert all(i.startswith("ai-") for i in cmd.ids)
    assert all(902 <= rect.y < 902 + 842 for rect in cmd.rects)  # on page 2
    assert cmd.ids[0] in r.model_text and c.state["created_ids"] == cmd.ids


async def test_unknown_anchor_is_a_tool_error_not_a_guess():
    with pytest.raises(ToolError, match="not found on p.1"):
        await canvas(Highlight(docs)).run(HighlightInput(page=1, anchor_text="Fourier"), ctx())


async def test_annotate_note_goes_to_margin_with_arrow():
    r = await canvas(Annotate(docs, CheckRegistry())).run(
        AnnotateInput(kind="circle", page=1, anchor_text="eigenvalue corresponding to v", note="λ: germe katsayısı"),
        ctx(),
    )
    cmd = r.ui_commands[0].root
    assert cmd.severity == "note" and cmd.arrow_id and cmd.note.at.x == 595 + 40


async def test_annotate_needs_exactly_one_target():
    with pytest.raises(ValueError):
        AnnotateInput(kind="circle", page=1, anchor_text="matrix", element_ids=["u1"])
    with pytest.raises(ValueError):
        AnnotateInput(kind="circle")


async def test_annotate_targets_student_elements():
    el = ElementSummary(id="u1", type="freedraw", author="user", bbox=Rect(x=100, y=300, width=120, height=30))
    r = await canvas(Annotate(docs, CheckRegistry())).run(AnnotateInput(kind="box", element_ids=["u1"]), ctx([el]))
    t = r.ui_commands[0].root.target
    assert t.x < 100 and t.width > 120  # padded around the element
    with pytest.raises(ToolError, match="Unknown element"):
        await canvas(Annotate(docs, CheckRegistry())).run(AnnotateInput(kind="box", element_ids=["nope"]), ctx())


# ---------------------------------------------------------------- I1

async def _check(checks, status):
    lines = [Rect(x=80, y=300 + 30 * i, width=200, height=24) for i in range(3)]
    return await checks.add(DOC, 1, lines, ["2x+3=9", "2x=6", "x=4"], status)


@pytest.mark.parametrize("status,expected", [
    ("not_equivalent", "mistake"), ("unparsed", "unverified"), ("implication_only", "unverified"), (None, "unverified"),
])
async def test_i1_red_only_for_verified_errors(status, expected):
    checks = CheckRegistry()
    rec = await _check(checks, {3: status} if status else {})
    r = await canvas(Annotate(docs, checks), checks).run(
        AnnotateInput(kind="circle", severity="mistake", check_id=rec.check_id, line_idx=3), ctx())
    assert r.ui_commands[0].root.severity == expected
    if expected != "mistake":
        assert r.model_text.startswith("I1:")


async def test_i1_refuses_marks_on_correct_lines_and_unchecked_mistakes():
    checks = CheckRegistry()
    rec = await _check(checks, {2: "equivalent"})
    tool = canvas(Annotate(docs, checks), checks)
    for sev in ("mistake", "unverified"):
        with pytest.raises(ToolError, match="correct"):
            await tool.run(AnnotateInput(kind="circle", severity=sev, check_id=rec.check_id, line_idx=2), ctx())
    with pytest.raises(ToolError, match="verified line"):
        await tool.run(AnnotateInput(kind="circle", severity="mistake", page=3, anchor_text="2x + 3 = 9"), ctx())


async def test_i1_check_of_another_document_is_unknown():
    checks = CheckRegistry()
    rec = await checks.add("other-doc", 1, [Rect(x=0, y=0, width=10, height=10)], ["x"], {1: "not_equivalent"})
    with pytest.raises(ToolError, match="Unknown check_id"):
        await canvas(Annotate(docs, checks), checks).run(
            AnnotateInput(kind="circle", severity="note", check_id=rec.check_id, line_idx=1), ctx())


# ---------------------------------------------------------------- I5 + validator

async def test_element_budget_refuses_whole_result_over_limit():
    tool = canvas(Annotate(docs, CheckRegistry()), limit=4)
    c = ctx()
    args = AnnotateInput(kind="circle", page=1, anchor_text="matrix", note="n")  # 3 elements
    await tool.run(args, c)
    with pytest.raises(ToolError, match="budget"):
        await tool.run(args, c)
    assert len(c.state["created_ids"]) == 3  # refused result not counted


async def test_validator_rejects_out_of_document_coordinates():
    el = ElementSummary(id="far", type="freedraw", author="user", bbox=Rect(x=99999, y=99999, width=10, height=10))
    with pytest.raises(ToolError, match="outside the document"):
        await canvas(Annotate(docs, CheckRegistry())).run(AnnotateInput(kind="box", element_ids=["far"]), ctx([el]))


async def test_write_text_avoids_previous_notes_in_same_turn():
    tool, c = canvas(WriteText(docs)), ctx()
    a = (await tool.run(WriteTextInput(page=1, text="Av = λv", near_anchor_text="eigenvector"), c)).ui_commands[0].root
    b = (await tool.run(WriteTextInput(page=1, text="det(A-λI)=0", near_anchor_text="eigenvector"), c)).ui_commands[0].root
    assert a.at.x == b.at.x and abs(a.at.y - b.at.y) >= 25


async def test_pan_to_page_and_anchor():
    r = await canvas(PanTo(docs)).run(PanToInput(page=3), ctx())
    rect = r.ui_commands[0].root.rect
    assert rect.y < 1804 < rect.y + rect.height


async def test_erase_only_own_known_elements():
    c = ctx([ElementSummary(id="ai-11111111", type="text", author="ai", bbox=Rect(x=0, y=0, width=1, height=1)),
             ElementSummary(id="u1", type="freedraw", author="user", bbox=Rect(x=0, y=0, width=1, height=1))])
    await canvas(Erase()).run(EraseInput(ids=["ai-11111111"]), c)
    for bad in (["u1"], ["ai-99999999"]):
        with pytest.raises(ToolError, match="only your own"):
            await canvas(Erase()).run(EraseInput(ids=bad), c)


# ---------------------------------------------------------------- contract details (SCOPE 4.5)

@pytest.mark.parametrize("bad", ["$\\lambda$", "\\frac{1}{2}", "x = $2$"])
def test_canvas_text_rejects_latex(bad):
    with pytest.raises(ValueError, match="Unicode"):
        WriteTextInput(page=1, text=bad)
    with pytest.raises(ValueError, match="Unicode"):
        AnnotateInput(kind="circle", page=1, anchor_text="matrix", note=bad)


def test_canvas_text_accepts_unicode_math():
    WriteTextInput(page=1, text="λ² − 4λ + 3 = 0 ⇒ λ = 1, 3")


async def test_status_labels_are_turkish():
    r = await canvas(Highlight(docs)).run(HighlightInput(page=2, anchor_text="characteristic polynomial"), ctx())
    assert r.label == "s.2 vurgulandı"
    assert canvas(Highlight(docs)).status_label == "Vurgulanıyor"


async def test_write_text_goes_beside_ask_box():
    from app.contracts.models import Point
    c = ctx()
    c.request.ask_at = Point(x=300, y=600)
    at = (await canvas(WriteText(docs)).run(WriteTextInput(page=1, text="ipucu"), c)).ui_commands[0].root.at
    assert abs(at.y + 12 - 600) < 30  # vertically centred on the ask box


async def test_write_text_goes_to_turn_anchor_without_ask_box():
    # accepted offer / proactive turn: no ask box, the text goes where the offer was
    from app.contracts.models import Point
    c = ctx()
    c.anchor = Point(x=640, y=500)
    at = (await canvas(WriteText(docs)).run(WriteTextInput(page=1, text="Soru: det = ?"), c)).ui_commands[0].root.at
    assert abs(at.y + 12 - 500) < 30


async def test_write_text_beside_quiz_card_stacks_and_passes_the_validator():
    # a graded quiz card off the pages: notes go in the column beside it, one under the other
    c = ctx()
    c.free_area = Rect(x=5000, y=300, width=400, height=600)
    tool = canvas(WriteText(docs))
    a = (await tool.run(WriteTextInput(page=1, text="1) Tanıma bir daha bak"), c)).ui_commands[0].root.at
    b = (await tool.run(WriteTextInput(page=1, text="3) det(A − λI) ne olmalı?"), c)).ui_commands[0].root.at
    assert (a.x, a.y) == (5000, 300) and b.x == 5000 and b.y > a.y + 15


async def test_validator_still_rejects_far_text_without_a_quiz_card():
    c = ctx()
    c.free_area = Rect(x=5000, y=300, width=400, height=600)
    r = await canvas(WriteText(docs)).run(WriteTextInput(page=1, text="x"), c)
    c2 = ctx()  # same command in a turn without the card's column
    with pytest.raises(ToolError, match="outside the document"):
        await CommandValidator(docs).after(r, c2)
