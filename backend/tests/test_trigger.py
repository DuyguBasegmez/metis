import asyncio
import json

from app.agent.decision_log import DecisionLog
from app.agent.hub import StreamHub
from app.agent.trigger import OFFER_TEXT, TriggerGate, classify_ink, decide_by_rules
from app.agent.turns import TurnManager
from app.contracts.models import (ElementSummary, HandwritingBlockDoneEvent, OfferAcceptedEvent, OfferDismissedEvent,
                                  PageDwellEvent, Rect)
from app.tools.doc_source import StubDocumentSource, stub_layouts

DOC = "d1"
VIEW = Rect(x=0, y=0, width=1000, height=800)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class RecordingTutor:
    def __init__(self):
        self.turns = []

    async def run(self, ctx):
        self.turns.append((ctx.cause, ctx.goal, type(ctx.request).__name__))


def setup():
    hub, clock, tutor = StreamHub(), Clock(), RecordingTutor()
    decisions = DecisionLog(hub)
    turns = TurnManager(hub, tutor, decisions)
    return hub, clock, tutor, decisions, turns, TriggerGate(turns, decisions, StubDocumentSource(), clock)


def dwell(seconds, page=1):
    return PageDwellEvent(type="page_dwell", doc_id=DOC, visible_pages=[page], viewport=VIEW, page=page, seconds=seconds)


def block(n_lines):
    els = [ElementSummary(id=f"u{k}", type="freedraw", author="user", bbox=Rect(x=650, y=300 + 50 * k, width=80, height=30))
           for k in range(n_lines)]
    return HandwritingBlockDoneEvent(type="handwriting_block_done", doc_id=DOC, visible_pages=[1], viewport=VIEW,
                                     viewport_png="iVBORw0KGgo=", elements_summary=els, element_ids=[e.id for e in els],
                                     bbox=Rect(x=650, y=300, width=80, height=50 * n_lines))


def ui_cmds(q):
    out = []
    while not q.empty():
        name, data = q.get_nowait()
        if name == "ui":
            out.append(json.loads(data)["command"])
    return out


# ---------------------------------------------------------------- rules (pure)

def test_rules_match_scope_policy():
    s = lambda ev, **kw: {"event": ev, "time_on_page_s": ev.get("seconds"), "last_quiz": None, "weak_topics": [],
                          "seconds_since_last_offer": None, **kw}
    assert decide_by_rules(s({"type": "page_dwell", "page": 1, "seconds": 30})).intervention == "stay_silent"
    d = decide_by_rules(s({"type": "page_dwell", "page": 1, "seconds": 300}))
    assert (d.intervention, d.help_kind) == ("offer_help_softly", "explain_current_passage")
    d = decide_by_rules(s({"type": "handwriting_block_done", "page": 1, "lines": 3}))
    assert (d.intervention, d.help_kind) == ("step_in_now", "check_handwritten_work")
    assert decide_by_rules(s({"type": "handwriting_block_done", "page": 1, "lines": 1})).intervention == "stay_silent"
    # I4: an offer 30 s ago blocks; one dismissal doubles the cooldown to 120 s
    assert decide_by_rules(s({"type": "page_dwell", "page": 1, "seconds": 600}, seconds_since_last_offer=30)).intervention == "stay_silent"
    assert decide_by_rules(s({"type": "page_dwell", "page": 1, "seconds": 600}, seconds_since_last_offer=90,
                             offers_dismissed_on_page=1)).intervention == "stay_silent"


# ---------------------------------------------------------------- gate

async def test_long_dwell_draws_offer_and_logs_decision():
    hub, clock, tutor, decisions, turns, gate = setup()
    async with hub.subscribe(DOC) as q:
        await gate.handle(dwell(30))
        await gate.handle(dwell(300))
        cmds = ui_cmds(q)
    assert [e.chosen for e in decisions.entries(DOC)] == ["stay_silent", "offer_help_softly"]
    assert len(cmds) == 1 and cmds[0]["cmd"] == "offer" and cmds[0]["id"].startswith("ai-")
    assert cmds[0]["at"]["x"] > 595  # margin lane right of the A4 page
    assert tutor.turns == []  # an offer costs no LLM call


async def test_i4_cooldown_then_dismissal_doubles_it():
    hub, clock, tutor, decisions, turns, gate = setup()
    async with hub.subscribe(DOC) as q:
        await gate.handle(dwell(300))
        offer = ui_cmds(q)[0]
        clock.t += 30
        await gate.handle(dwell(360))
        assert decisions.entries(DOC)[-1].chosen == "stay_silent" and "I4" in decisions.entries(DOC)[-1].rationale
        await gate.handle(OfferDismissedEvent(type="offer_dismissed", doc_id=DOC, visible_pages=[1], viewport=VIEW,
                                              offer_id=offer["offer_id"]))
        erased = ui_cmds(q)
        assert erased[0]["cmd"] == "erase" and erased[0]["ids"] == [offer["id"]]
        clock.t += 70  # 100 s after the offer: past 60 s, inside the doubled 120 s
        await gate.handle(dwell(420))
    assert decisions.entries(DOC)[-1].chosen == "stay_silent"
    assert [e.chosen for e in decisions.entries(DOC)].count("back_off") == 1


async def test_accepting_offer_erases_it_and_starts_offer_turn():
    hub, clock, tutor, decisions, turns, gate = setup()
    async with hub.subscribe(DOC) as q:
        await gate.handle(dwell(300))
        offer = ui_cmds(q)[0]
        await gate.handle(OfferAcceptedEvent(type="offer_accepted", doc_id=DOC, visible_pages=[1], viewport=VIEW,
                                             offer_id=offer["offer_id"]))
        await turns.drain()
        erase = ui_cmds(q)
    assert erase[0]["cmd"] == "erase" and erase[0]["ids"] == [offer["id"]]
    assert tutor.turns[0][0] == "offer" and "page 1" in tutor.turns[0][1]


async def test_finished_handwriting_steps_in_with_proactive_check():
    hub, clock, tutor, decisions, turns, gate = setup()
    await gate.handle(block(1))
    await gate.handle(block(3))
    await turns.drain()
    assert [e.chosen for e in decisions.entries(DOC)] == ["stay_silent", "step_in_now"]
    assert tutor.turns == [("proactive", tutor.turns[0][1], "HandwritingBlockDoneEvent")]
    assert "check_handwritten_work" in tutor.turns[0][1]


async def test_busy_document_drops_event():
    hub, clock, tutor, decisions, turns, gate = setup()
    turns.is_busy = lambda doc_id: True
    await gate.handle(block(3))
    assert decisions.entries(DOC)[-1].chosen == "dropped_busy" and tutor.turns == []


# ---------------------------------------------------------------- Jev (fake transport)

import asyncio  # noqa: E402

import httpx  # noqa: E402

from app.agent.trigger import JevDecider  # noqa: E402


def jev(intervention, conf, help_kind="explain_current_passage", delay=0.0, status=200):
    async def handler(request):
        body = json.loads(request.content)
        assert body["model"] == "typesafe/jev-1.16" and set(body["questions"]) == {"intervention", "help_kind", "student_seems_stuck"}
        await asyncio.sleep(delay)
        probs = {k: (0.9 if k == intervention else 0.05) for k in ("stay_silent", "offer_help_softly", "step_in_now")}
        return httpx.Response(status, json={"answers": {
            "intervention": {"type": "choice", "choice": intervention, "probabilities": probs, "confidence": conf},
            "help_kind": {"type": "choice", "choice": help_kind, "probabilities": {help_kind: 0.9}, "confidence": 0.9},
            "student_seems_stuck": {"type": "score", "score": 0.5, "confidence": 0.5}}})
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return JevDecider("k", "typesafe/jev-1.16", "https://openrouter.ai/api", timeout=0.2, client=client)


def st(ev, **kw):
    return {"event": ev, "time_on_page_s": ev.get("seconds"), "last_quiz": None, "weak_topics": [],
            "seconds_since_last_offer": None, **kw}


DWELL_300 = {"type": "page_dwell", "page": 1, "seconds": 300}


async def test_jev_confident_decision_is_used():
    d = await jev("offer_help_softly", 0.8)(st(DWELL_300))
    assert (d.source, d.intervention, d.confidence) == ("jev", "offer_help_softly", 0.8)
    assert d.detail["jev_intervention"]["offer_help_softly"] == 0.9


async def test_jev_unsure_slow_or_failing_falls_back_to_rules():
    for decider in (jev("stay_silent", 0.3), jev("stay_silent", 0.9, delay=0.5), jev("stay_silent", 0.9, status=500)):
        d = await decider(st(DWELL_300))
        assert d.source == "rules" and d.intervention == "offer_help_softly"  # the rules' answer for 300 s


async def test_jev_cannot_skip_i4_or_step_in_on_dwell():
    d = await jev("offer_help_softly", 0.95)(st(DWELL_300, seconds_since_last_offer=10))
    assert d.intervention == "stay_silent" and "I4" in d.rationale  # precheck runs before Jev
    d = await jev("step_in_now", 0.95)(st(DWELL_300))
    assert d.intervention == "offer_help_softly"  # step_in only after handwriting or a quiz answer


# ---------------------------------------------------------------- ink on the printed page


def _line_words(page=1, block=1, line=0):
    layout = stub_layouts()[page - 1]
    return [w for w in layout.words if (w.block, w.line) == (block, line)], layout.words


def _ink_event(strokes, page=1):
    els = [ElementSummary(id=f"s{k}", type="freedraw", author="user", bbox=r) for k, r in enumerate(strokes)]
    x0 = min(r.x for r in strokes)
    y0 = min(r.y for r in strokes)
    x1 = max(r.x + r.width for r in strokes)
    y1 = max(r.y + r.height for r in strokes)
    return HandwritingBlockDoneEvent(type="handwriting_block_done", doc_id=DOC, visible_pages=[page], viewport=VIEW,
                                     viewport_png="iVBORw0KGgo=", elements_summary=els, element_ids=[e.id for e in els],
                                     bbox=Rect(x=x0, y=y0, width=x1 - x0, height=y1 - y0), page=page)


def _underline(words):
    """A pen line just under the words, as a student draws it."""
    return Rect(x=words[0].x0, y=words[0].y1 + 2, width=words[-1].x1 - words[0].x0, height=4)


def _question_mark(words):
    """A "?" in the empty space right of the line: curve + dot."""
    x = max(w.x1 for w in words) + 30
    return [Rect(x=x, y=words[0].y0, width=20, height=40), Rect(x=x + 6, y=words[0].y0 + 50, width=6, height=6)]


def test_classify_ink():
    line, words = _line_words()
    marked_text = " ".join(w.text for w in line)
    kind, marked = classify_ink([_underline(line), *_question_mark(line)], words)
    assert kind == "question" and " ".join(w.text for w in marked) == marked_text
    two_lines = [_underline(line), _underline(_line_words(line=1)[0]), _underline(_line_words(line=2)[0])]
    assert classify_ink(two_lines, words)[0] == "marking"
    off_page = [Rect(x=650, y=300 + 50 * k, width=80, height=30) for k in range(4)]
    assert classify_ink(off_page, words) == ("solution", [])
    # an underline plus a whole solution written in the margin is written work, not a question
    assert classify_ink([_underline(line), *off_page, *_question_mark(line)], words)[0] == "solution"


async def test_question_mark_on_print_explains_the_passage_not_checks_it():
    hub, clock, tutor, decisions, turns, gate = setup()
    gate._doc(DOC).last_offer_at = clock()  # inside the I4 cooldown: a question is still answered
    line, _ = _line_words()
    await gate.handle(_ink_event([_underline(line), *_question_mark(line)]))
    await asyncio.sleep(0)
    entry = decisions.records(DOC)[-1]
    assert (entry.entry.chosen, entry.payload["help_kind"]) == ("step_in_now", "explain_marked_passage")
    assert entry.payload["state"]["event"]["ink"] == "question"
    assert len(tutor.turns) == 1
    cause, goal, _ = tutor.turns[0]
    assert cause == "proactive"
    assert " ".join(w.text for w in line) in goal and '<document page="1">' in goal
    assert "do not call check_handwritten_work" in goal


async def test_underlining_while_reading_only_offers():
    hub, clock, tutor, decisions, turns, gate = setup()
    lines = [_line_words(line=k)[0] for k in range(3)]
    async with hub.subscribe(DOC) as q:
        await gate.handle(_ink_event([_underline(w) for w in lines]))
        cmds = ui_cmds(q)
    assert tutor.turns == []
    assert [c["cmd"] for c in cmds] == ["offer"] and cmds[0]["text"] == OFFER_TEXT["explain_marked_passage"]
    assert decisions.records(DOC)[-1].payload["state"]["event"]["marked_words"] == sum(len(w) for w in lines)


async def test_solution_in_empty_space_is_still_checked():
    hub, clock, tutor, decisions, turns, gate = setup()
    await gate.handle(block(3))
    await asyncio.sleep(0)
    assert decisions.records(DOC)[-1].payload["state"]["event"]["ink"] == "solution"
    assert decisions.records(DOC)[-1].payload["help_kind"] == "check_handwritten_work"
