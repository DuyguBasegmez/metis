import json

from app.agent.decision_log import DecisionLog
from app.agent.hub import StreamHub
from app.agent.trigger import TriggerGate, decide_by_rules
from app.agent.turns import TurnManager
from app.contracts.models import (ElementSummary, HandwritingBlockDoneEvent, OfferAcceptedEvent, OfferDismissedEvent,
                                  PageDwellEvent, Rect)
from app.tools.doc_source import StubDocumentSource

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
