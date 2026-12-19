import json
from types import SimpleNamespace

from app.agent.hub import StreamHub
from app.agent.turns import TurnManager
from app.agent.unavailable import UNAVAILABLE, UnavailableTutor
from app.tools.doc_source import DbDocumentSource, StubDocumentSource, _layout_from_row


def test_layout_uses_the_shared_canvas_conversion():
    row = SimpleNamespace(n=2, width=595, height=842, canvas_x=0, canvas_y=902,
                          words=[[72, 100, 120, 111, "matrix", 0, 0, 0]])
    w = _layout_from_row(row).words[0]
    assert (w.x0, w.y0, w.x1, w.y1, w.text) == (72, 1002, 120, 1013, "matrix")


async def test_unknown_or_malformed_doc_has_no_pages_and_no_db_call():
    src = DbDocumentSource()
    assert await src.page_count("not-a-uuid") == 0
    assert await src.page_layout("not-a-uuid", 1) is None
    assert await src.search_pages("not-a-uuid", "x") == []


async def test_stub_search_pages():
    src = StubDocumentSource()
    assert await src.search_pages("d", "characteristic polynomial") == [2]
    assert await src.search_pages("d", "fourier") == []


async def test_no_llm_key_sends_clear_error_not_canned_answer():
    hub = StreamHub()
    turns = TurnManager(hub, UnavailableTutor())
    async with hub.subscribe("d1") as q:
        turns.start("d1", "chat")
        await turns.drain()
        events = []
        while not q.empty():
            n, d = q.get_nowait()
            events.append((n, json.loads(d)))
    assert [n for n, _ in events] == ["turn_start", "error"]
    assert events[1][1]["message"] == UNAVAILABLE
    assert not any(n == "text_delta" for n, _ in events)


def test_prefix_tsquery_handles_turkish_and_strips_operators():
    from app.tools.doc_source import prefix_tsquery

    assert prefix_tsquery("zincir kuralı") == "zincir:* & kuralı:*"
    assert prefix_tsquery("a & b | !c") == "a:* & b:* & c:*"
    assert prefix_tsquery("()&|") is None
