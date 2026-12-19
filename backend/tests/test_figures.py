import pymupdf
import pytest

from app.agent.decision_log import DecisionLog
from app.agent.doc_map import DocumentMaps
from app.agent.figures import Figure, FigureIndex, extract
from app.agent.history import ConversationStore
from app.agent.hub import StreamHub
from app.agent.invariants import CommandValidator, ElementBudget, guarded
from app.agent.tutor import Tutor
from app.agent.turns import TurnCtx, TurnManager
from app.contracts.models import ChatRequest, Rect
from app.tools.base import ToolError
from app.tools.canvas import Annotate, AnnotateInput, PanTo, PanToInput, WriteText, WriteTextInput
from app.agent.checks import CheckRegistry
from app.tools.doc_source import StubDocumentSource
from tests.fakes import ScriptedLLM, message, text

DOC = "d1"
P2 = 902.0  # canvas y of page 2 in the stub document
FIG = Figure("fig-2-1", 2, Rect(x=100, y=P2 + 150, width=300, height=210), "picture", "Şekil 1: tepe noktası")


def make_docs():
    docs = StubDocumentSource()
    docs.figures.put(DOC, {2: [FIG]})
    return docs


def ctx():
    req = ChatRequest(doc_id=DOC, visible_pages=[2], viewport=Rect(x=0, y=P2, width=800, height=600),
                      viewport_png="x", message="m")
    return TurnCtx(turn_id="t", doc_id=DOC, cause="chat", goal=None, request=req, hub=StreamHub())


def canvas(tool, docs):
    return guarded(tool, CommandValidator(docs), ElementBudget(25))


def test_extract_finds_pictures_and_drawn_charts_with_captions(tmp_path):
    d = pymupdf.open()
    d.new_page()
    p = d.new_page(width=595, height=842)
    pic = pymupdf.open()
    ip = pic.new_page(width=200, height=120)
    ip.draw_rect(ip.rect, fill=(0.9, 0.9, 1))
    p.insert_image(pymupdf.Rect(100, 150, 400, 330), stream=ip.get_pixmap().tobytes("png"))
    p.insert_text((110, 350), "Figure 1: a parabola", fontsize=11)
    p.insert_image(pymupdf.Rect(500, 40, 512, 52), stream=ip.get_pixmap().tobytes("png"))  # an icon: ignored
    p.draw_line((100, 700), (450, 700))
    for i, h in enumerate([60, 120, 90]):
        p.draw_rect(pymupdf.Rect(130 + i * 60, 700 - h, 170 + i * 60, 700), fill=(0.3, 0.6, 0.3))
    p.insert_text((110, 725), "Chart 2: speed", fontsize=11)
    d.save(path := tmp_path / "f.pdf")

    figs = extract(str(path), {1: (0, 0), 2: (0, P2)})[2]
    assert [f.kind for f in figs] == ["picture", "drawing"]
    pic, chart = figs
    assert pic.id == "fig-2-1" and (round(pic.rect.x), round(pic.rect.y)) == (100, P2 + 150)  # canvas coordinates
    assert pic.caption == "Figure 1: a parabola" and chart.caption == "Chart 2: speed"
    assert 1 not in extract(str(path), {1: (0, 0), 2: (0, P2)})  # a page without figures has none


async def test_annotate_marks_a_figure_or_one_ninth_of_it():
    docs = make_docs()
    whole = (await canvas(Annotate(docs, CheckRegistry()), docs).run(
        AnnotateInput(figure_id="fig-2-1", kind="box"), ctx())).ui_commands[0].root
    part = (await canvas(Annotate(docs, CheckRegistry()), docs).run(
        AnnotateInput(figure_id="fig-2-1", region="top-right", note="Tepe noktası burada"), ctx())).ui_commands[0].root
    assert whole.target.width > FIG.rect.width and whole.target.y < FIG.rect.y  # the whole figure, padded
    t = part.target  # top-right ninth: x in [300, 400], y in [P2+150, P2+220] (plus padding)
    assert 290 < t.x < 310 and P2 + 140 < t.y < P2 + 155 and t.width < 120
    assert part.note is not None and part.arrow_id  # a note in the margin with an arrow to the region


async def test_unknown_figure_is_a_tool_error_not_a_guess():
    docs = make_docs()
    with pytest.raises(ToolError, match="Unknown figure"):
        await canvas(Annotate(docs, CheckRegistry()), docs).run(AnnotateInput(figure_id="fig-9-9"), ctx())


async def test_figure_targets_need_no_other_target():
    with pytest.raises(ValueError, match="exactly one target"):
        AnnotateInput(figure_id="fig-2-1", anchor_text="x", page=2)


async def test_pan_to_and_write_text_beside_a_figure():
    docs = make_docs()
    pan = (await canvas(PanTo(docs), docs).run(PanToInput(page=2, figure_id="fig-2-1"), ctx())).ui_commands[0].root
    assert pan.rect.y <= FIG.rect.y and pan.rect.y + pan.rect.height >= FIG.rect.y + FIG.rect.height
    note = (await canvas(WriteText(docs), docs).run(
        WriteTextInput(page=2, text="Burada türev sıfır", near_figure_id="fig-2-1"), ctx())).ui_commands[0].root
    assert P2 <= note.at.y <= P2 + 842  # beside the figure, on its page


async def test_tutor_context_and_map_list_figures():
    docs = make_docs()
    assert "figures: fig-2-1" in await DocumentMaps(docs).get(DOC)
    llm, hub, history = ScriptedLLM(message(text("Tamam."))), StreamHub(), ConversationStore()
    decisions = DecisionLog(hub)
    tutor = Tutor(llm, [], docs, history, decisions)
    turns = TurnManager(hub, tutor, decisions)
    turns.start(DOC, "chat", request=ChatRequest(doc_id=DOC, visible_pages=[2], viewport=Rect(x=0, y=P2, width=800, height=600),
                                                 viewport_png="x", message="grafikte ne var?"))
    await turns.drain()
    sent = llm.requests[0]["messages"][0]["content"][-1]["text"]
    assert '<figures>\np.2: fig-2-1 (picture, caption "Şekil 1: tepe noktası")\n</figures>' in sent


async def test_figures_never_break_a_turn():
    class Broken(FigureIndex):
        async def _load(self, doc_id):
            raise OSError("pdf gone")

    docs = StubDocumentSource()
    docs.figures = Broken(docs)
    assert await docs.figures.on_page(DOC, 2) == []
