"""Owner: B. Trigger gate for the proactive tutor (SCOPE-v2.md 3, I4).

event → compact state → decision (rules; Jev plugs in here once we have API access) → policy:
  stay_silent        log only
  offer_help_softly  draw a small offer in the margin (no LLM call); accepting it starts a Tutor turn
                     with cause "offer" and the planned help_kind as its goal
  step_in_now        start a Tutor turn right away with cause "proactive"

I4 lives here, not on a tool: offers are made by the gate, not by the model. At most one unsolicited
intervention per document per OFFER_COOLDOWN_S; every dismissal on a page doubles the cooldown there.
Every decision, silence included, goes to the decision log.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

from app.agent.decision_log import DecisionLog
from app.agent.handwriting import cluster_lines
from app.agent.ids import ai_id, command_id
from app.agent.turns import TurnManager
from app.config import settings
from app.contracts.models import (
    EraseCommand,
    EventContext,
    HandwritingBlockDoneEvent,
    OfferAcceptedEvent,
    OfferCommand,
    OfferDismissedEvent,
    PageDwellEvent,
    Point,
    UICommand,
    UIEvent,
)
from app.tools.doc_source import DocumentSource

log = logging.getLogger(__name__)

INTERVENTIONS = ["stay_silent", "offer_help_softly", "step_in_now"]
OFFER_COOLDOWN_S = 60.0
MIN_HANDWRITING_LINES = 2

OFFER_TEXT = {
    "check_handwritten_work": "Çözümünü kontrol edeyim mi?",
    "explain_current_passage": "Takıldın mı? Bu kısmı birlikte açalım mı?",
    "ask_quick_check_question": "Kısa bir soruyla pekiştirelim mi?",
    "review_weak_topic": "Zorlandığın konuya birlikte bakalım mı?",
}

GOALS = {
    "check_handwritten_work": (
        "The student just finished writing a solution by hand. Check it with check_handwritten_work, say "
        "what you read, mark only verified mistakes and give the first hint. Keep it short."
    ),
    "explain_current_passage": (
        "The student has been on page {page} for a while and wants help. Explain the passage in view that "
        "is most likely hard, briefly, and point at it on the board. End with one question."
    ),
    "ask_quick_check_question": (
        "Ask the student one short question that checks understanding of page {page}, then wait."
    ),
    "review_weak_topic": (
        "Briefly review the student's weak topic ({topics}) with a page link and ask one question."
    ),
}


@dataclass
class GateDecision:
    intervention: str
    help_kind: str | None
    rationale: str
    source: str = "rules"
    confidence: float | None = None  # rules are deterministic; Jev returns calibrated probabilities


def decide_by_rules(state: dict) -> GateDecision:
    """Cheap, explainable rules over the compact state (the same dict the eval scenarios use).

    state: event {type, page, seconds?, lines?}, time_on_page_s, last_quiz {correct, topic} | None,
    weak_topics, page_topics?, seconds_since_last_offer | None, offers_dismissed_on_page?
    """
    event = state["event"]
    kind = event["type"]
    since = state.get("seconds_since_last_offer")
    cooldown = OFFER_COOLDOWN_S * 2 ** state.get("offers_dismissed_on_page", 0)

    if kind == "offer_dismissed":
        return GateDecision("stay_silent", None, "The student dismissed an offer.")
    if since is not None and since < cooldown:
        return GateDecision("stay_silent", None, f"I4 cooldown: last offer {since:.0f} s ago (< {cooldown:.0f} s).")

    if kind == "quiz_answered":
        quiz = state.get("last_quiz") or {}
        if quiz.get("correct") is False:
            return GateDecision("step_in_now", "review_weak_topic", f"Wrong quiz answer on {quiz.get('topic')}.")
        return GateDecision("stay_silent", None, "Correct quiz answer.")

    if kind == "handwriting_block_done":
        lines = event.get("lines", 0)
        if lines < MIN_HANDWRITING_LINES:
            return GateDecision("stay_silent", None, f"Only {lines} handwritten line(s): not a solution yet.")
        return GateDecision("step_in_now", "check_handwritten_work", f"Finished a {lines}-line handwritten block.")

    if kind == "page_dwell":
        dwell = state.get("time_on_page_s") or event.get("seconds", 0)
        if dwell < settings.proactive_dwell_s:
            return GateDecision("stay_silent", None, f"{dwell:.0f} s on the page is normal reading.")
        weak_here = set(state.get("weak_topics") or []) & set(state.get("page_topics") or [])
        if weak_here:
            return GateDecision("offer_help_softly", "review_weak_topic",
                                f"{dwell:.0f} s on a page about a weak topic ({', '.join(sorted(weak_here))}).")
        if since is not None:
            return GateDecision("offer_help_softly", "ask_quick_check_question",
                                f"{dwell:.0f} s on the page after earlier help: check understanding.")
        return GateDecision("offer_help_softly", "explain_current_passage", f"{dwell:.0f} s without moving on.")

    return GateDecision("stay_silent", None, f"No rule for {kind}.")


@dataclass
class _Offer:
    offer_id: str
    element_id: str
    help_kind: str
    page: int | None
    goal: str


@dataclass
class _DocState:
    last_offer_at: float | None = None
    dismissed_on_page: dict[int, int] = field(default_factory=dict)
    offers: dict[str, _Offer] = field(default_factory=dict)


class TriggerGate:
    def __init__(self, turns: TurnManager, decisions: DecisionLog, docs: DocumentSource,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.turns, self.decisions, self.docs, self.clock = turns, decisions, docs, clock
        self._docs: dict[str, _DocState] = {}

    # -------------------------------------------------------------- state

    def _doc(self, doc_id: str) -> _DocState:
        return self._docs.setdefault(doc_id, _DocState())

    def state_for(self, event: EventContext) -> dict:
        st = self._doc(event.doc_id)
        page = getattr(event, "page", None) or (event.visible_pages[0] if event.visible_pages else None)
        ev: dict = {"type": event.type, "page": page}
        if isinstance(event, PageDwellEvent):
            ev["seconds"] = event.seconds
        if isinstance(event, HandwritingBlockDoneEvent):
            by_id = {e.id: e for e in event.elements_summary}
            boxes = [by_id[i].bbox for i in event.element_ids if i in by_id and by_id[i].author == "user"]
            ev["lines"] = len(cluster_lines(boxes)) if boxes else 0
        since = None if st.last_offer_at is None else self.clock() - st.last_offer_at
        return {
            "event": ev,
            "time_on_page_s": event.seconds if isinstance(event, PageDwellEvent) else None,
            "last_quiz": None,  # filled once quizzes land
            "weak_topics": [],  # filled from the learner model once wired
            "seconds_since_last_offer": since,
            "offers_dismissed_on_page": st.dismissed_on_page.get(page, 0) if page else 0,
        }

    # -------------------------------------------------------------- handling

    async def handle(self, event: EventContext) -> None:
        if isinstance(event, OfferAcceptedEvent):
            return self._accepted(event)
        if isinstance(event, OfferDismissedEvent):
            return self._dismissed(event)
        if self.turns.is_busy(event.doc_id):
            self.decisions.record(event.doc_id, trigger=event.type, options=INTERVENTIONS, chosen="dropped_busy",
                                  rationale="A turn is already running for this document.")
            return
        started = self.clock()
        state = self.state_for(event)
        decision = decide_by_rules(state)
        latency_ms = int((self.clock() - started) * 1000)
        self.decisions.record(
            event.doc_id, trigger=event.type, options=INTERVENTIONS, chosen=decision.intervention,
            confidence=decision.confidence, rationale=decision.rationale, latency_ms=latency_ms,
            payload={"source": decision.source, "help_kind": decision.help_kind, "state": state},
        )
        if decision.intervention == "stay_silent" or decision.help_kind is None:
            return
        page = state["event"]["page"]
        goal = GOALS[decision.help_kind].format(page=page, topics=", ".join(state["weak_topics"]) or "-")
        self._doc(event.doc_id).last_offer_at = self.clock()
        if decision.intervention == "step_in_now":
            self.turns.try_start_proactive(event.doc_id, request=event, goal=goal, trigger=event.type)
        else:
            await self._offer(event, decision.help_kind, page, goal)

    async def _offer(self, event: EventContext, help_kind: str, page: int | None, goal: str) -> None:
        offer = _Offer(f"off-{uuid.uuid4().hex[:8]}", ai_id(), help_kind, page, goal)
        self._doc(event.doc_id).offers[offer.offer_id] = offer
        cmd = OfferCommand(command_id=command_id(), cmd="offer", offer_id=offer.offer_id, id=offer.element_id,
                           text=OFFER_TEXT[help_kind], at=await self._offer_at(event, page))
        self.turns.hub.publish(event.doc_id, UIEvent(turn_id=f"gate-{offer.offer_id}", command=UICommand(root=cmd)))

    async def _offer_at(self, event: EventContext, page: int | None) -> Point:
        """Beside the handwriting block, else in the margin lane of the page, level with the view."""
        if isinstance(event, HandwritingBlockDoneEvent):
            return Point(x=event.bbox.x + event.bbox.width + 24, y=event.bbox.y)
        layout = await self.docs.page_layout(event.doc_id, page) if page else None
        v = event.viewport
        if layout is None:
            return Point(x=v.x + v.width - 320, y=v.y + 60)
        y = min(max(v.y + 60, layout.canvas_y), layout.canvas_y + layout.height - 80)
        return Point(x=layout.canvas_x + layout.width + 40, y=y)

    def _remove(self, doc_id: str, offer: _Offer) -> None:
        cmd = EraseCommand(command_id=command_id(), cmd="erase", ids=[offer.element_id])
        self.turns.hub.publish(doc_id, UIEvent(turn_id=f"gate-{offer.offer_id}", command=UICommand(root=cmd)))

    def _accepted(self, event: OfferAcceptedEvent) -> None:
        offer = self._doc(event.doc_id).offers.pop(event.offer_id, None)
        if offer is None:
            self.decisions.record(event.doc_id, trigger="offer_accepted", chosen="ignored",
                                  rationale=f"Unknown or expired offer {event.offer_id}.")
            return
        self._remove(event.doc_id, offer)
        self._doc(event.doc_id).dismissed_on_page.pop(offer.page, None)
        self.decisions.record(event.doc_id, trigger="offer_accepted", options=["start_tutor"], chosen="start_tutor",
                              rationale=f"The student accepted the offer ({offer.help_kind}).",
                              payload={"offer_id": offer.offer_id, "help_kind": offer.help_kind})
        self.turns.start(event.doc_id, "offer", request=event, goal=offer.goal)

    def _dismissed(self, event: OfferDismissedEvent) -> None:
        st = self._doc(event.doc_id)
        offer = st.offers.pop(event.offer_id, None)
        if offer is None:
            return
        self._remove(event.doc_id, offer)
        n = st.dismissed_on_page.get(offer.page, 0) + 1
        st.dismissed_on_page[offer.page] = n
        self.decisions.record(event.doc_id, trigger="offer_dismissed", chosen="back_off",
                              rationale=f"Dismissed: cooldown on page {offer.page} is now "
                                        f"{OFFER_COOLDOWN_S * 2 ** n:.0f} s (I4).",
                              payload={"offer_id": offer.offer_id, "help_kind": offer.help_kind})
