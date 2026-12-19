"""Owner: B. Trigger gate for the proactive tutor (SCOPE-v2.md 3, I4).

event → compact state → cheap rules (I4 cooldown, dismissals) → Jev (typed decision model, 1.5 s budget;
rules on timeout, error or confidence < JEV_MIN_CONFIDENCE) → policy:
  stay_silent        log only
  offer_help_softly  draw a small offer in the margin (no LLM call); accepting it starts a Tutor turn
                     with cause "offer" and the planned help_kind as its goal
  step_in_now        start a Tutor turn right away with cause "proactive"

I4 lives here, not on a tool: offers are made by the gate, not by the model. At most one unsolicited
intervention per document per OFFER_COOLDOWN_S; every dismissal on a page doubles the cooldown there.
Every decision, silence included, goes to the decision log.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Awaitable, Callable

import httpx

from app.agent import geometry as geo
from app.agent.decision_log import DecisionLog
from app.agent.handwriting import cluster_lines, ink_rows
from app.agent.ids import ai_id, command_id
from app.agent.learning import Learner, weak_topics
from app.agent.prompts import wrap_document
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
    Rect,
    UICommand,
    UIEvent,
)
from app.tools.doc_source import DocumentSource, Word

log = logging.getLogger(__name__)

INTERVENTIONS = ["stay_silent", "offer_help_softly", "step_in_now"]
HELP_KINDS = ["check_handwritten_work", "explain_current_passage", "ask_quick_check_question", "review_weak_topic",
              "explain_marked_passage"]
JEV_TIMEOUT_S = 1.5
JEV_MIN_CONFIDENCE = 0.6
STEP_IN_EVENTS = {"handwriting_block_done", "quiz_answered"}
REAL_USE_DWELL_S = 240.0  # the policy the eval labels describe; the live demo runs with PROACTIVE_DWELL_S=30  # SCOPE 3.4: step in only after these
OFFER_COOLDOWN_S = 60.0
QUIZ_NOTE_GAP = 24.0  # between the quiz card and Metis's notes beside it
QUIZ_NOTE_MIN_H = 600.0
MIN_HANDWRITING_LINES = 2

OFFER_TEXT = {
    "check_handwritten_work": "Çözümünü kontrol edeyim mi?",
    "explain_current_passage": "Takıldın mı? Bu kısmı birlikte açalım mı?",
    "ask_quick_check_question": "Kısa bir soruyla pekiştirelim mi?",
    "review_weak_topic": "Zorlandığın konuya birlikte bakalım mı?",
    "explain_marked_passage": "İşaretlediğin kısmı açıklayayım mı?",
}

# There is no ask box in these turns (cause "proactive" / "offer"): what the student should see goes
# on the board. The chat text only lands in the history panel.
GOALS = {
    "check_handwritten_work": (
        "The student just finished writing a solution by hand. Check it with check_handwritten_work and "
        "mark only verified mistakes. Put what you read and the first hint in the annotate note on the "
        "marked line, so it can be read on the board. Keep it short."
    ),
    "explain_current_passage": (
        "The student has been on page {page} for a while and wants help. Point at the passage in view that "
        "is most likely hard (highlight it) and write a short explanation and one question on the board with "
        "write_text."
    ),
    "ask_quick_check_question": (
        "Write one short question that checks understanding of page {page} on the board with write_text "
        "(no near_anchor_text: it goes where the offer was, and the student answers right below it). "
        "Do not answer it."
    ),
    "review_weak_topic": (
        "Briefly review the student's weak topic ({topics}): point at it on the board and write one question "
        "with write_text."
    ),
    # explain_marked_passage: built by marked_goal(), because it carries the marked text
}


# ---------------------------------------------------------------- ink on the printed page
#
# A handwriting block is not always written work. Ink on top of the printed text (an underline, a
# circle) marks the document; with a small mark beside it (a "?") it is a question about that
# passage. Only ink in empty space is a solution to check. Decided from geometry, without a model:
# the stroke boxes against the page's word boxes, both in canvas coordinates.

INK_PAD = 6.0  # an underline sits a few units below the words it marks
FLAT_MAX_HEIGHT = 12.0  # a stroke this low (and wide) is an underline or a strike-through, not a circle
MAX_QUESTION_STROKES = 3  # "?" is a curve and a dot; more ink off the print is written work
MAX_PASSAGE_WORDS = 80


def _touches(r: Rect, w: Word, pad: float) -> bool:
    return r.x - pad < w.x1 and w.x0 < r.x + r.width + pad and r.y - pad < w.y1 and w.y0 < r.y + r.height + pad


def _marked_by(r: Rect, words: list[Word]) -> set[Word]:
    """The words one stroke marks.

    Flat stroke (underline, strike-through): the one line it runs through or sits just under, only the
    words it spans. Anything else (circle, box, bracket): the words whose centre it encloses.
    """
    if r.height <= FLAT_MAX_HEIGHT and r.width > r.height:
        cy = r.y + r.height / 2
        spanned = [w for w in words if w.x0 < r.x + r.width and r.x < w.x1]

        def distance(w: Word) -> float:  # an underline is near the line's bottom, a strike-through near its middle
            return min(abs(cy - w.y1), 1.5 * abs(cy - (w.y0 + w.y1) / 2))

        near = [w for w in spanned if distance(w) <= 2 * INK_PAD]
        if not near:
            return set()
        best = min(near, key=distance)
        return {w for w in near if (w.block, w.line) == (best.block, best.line)}
    return {w for w in words
            if r.x <= (w.x0 + w.x1) / 2 <= r.x + r.width and r.y <= (w.y0 + w.y1) / 2 <= r.y + r.height}


def classify_ink(strokes: list[Rect], words: list[Word]) -> tuple[str, list[Word]]:
    """("solution" | "marking" | "question", the printed words the ink marks, in reading order)."""
    on = [r for r in strokes if any(_touches(r, w, INK_PAD) for w in words)]
    off = len(strokes) - len(on)
    if not on or off > MAX_QUESTION_STROKES:
        return "solution", []
    hit: set[Word] = set()
    for r in on:
        hit |= _marked_by(r, words)
    return ("marking" if off == 0 else "question"), [w for w in words if w in hit]


def passage_text(words: list[Word]) -> str:
    lines: list[list[str]] = []
    key = None
    for w in words[:MAX_PASSAGE_WORDS]:
        if (w.block, w.line) != key:
            lines.append([])
            key = (w.block, w.line)
        lines[-1].append(w.text)
    return "\n".join(" ".join(line) for line in lines)


def marked_goal(page: int | None, ink: str, words: list[Word]) -> str:
    how = "underlined or circled it and drew a question mark" if ink == "question" else "underlined or circled it"
    return (
        f"The student marked printed text on page {page} ({how}): they are asking about this passage.\n"
        f"{wrap_document(page or 0, passage_text(words))}\n"
        "Highlight the marked lines and explain them on the board with write_text, beside the student's marks. "
        "If it is a worked example or a derivation, go through it step by step and say why each step follows. "
        "If it is an exercise the student has not solved yet, give the first hint instead of the answer. "
        "The marks are a question, not the student's written work: do not call check_handwritten_work."
    )


@dataclass
class GateDecision:
    intervention: str
    help_kind: str | None
    rationale: str
    source: str = "rules"
    confidence: float | None = None  # rules are deterministic; Jev returns calibrated probabilities
    detail: dict = field(default_factory=dict)  # Jev's probabilities, fallback reason: for the decision log


def precheck(state: dict) -> GateDecision | None:
    """Cheap rules that always win, before any model: dismissals and the I4 cooldown."""
    since = state.get("seconds_since_last_offer")
    cooldown = OFFER_COOLDOWN_S * 2 ** state.get("offers_dismissed_on_page", 0)
    ink = state["event"].get("ink")
    if state["event"]["type"] == "offer_dismissed":
        return GateDecision("stay_silent", None, "The student dismissed an offer.")
    if ink == "question":  # the student asked, so I4 (a limit on unsolicited help) does not apply
        return GateDecision("step_in_now", "explain_marked_passage",
                            "Marked printed text and drew a question mark beside it: a question about the passage.")
    if since is not None and since < cooldown:
        return GateDecision("stay_silent", None, f"I4 cooldown: last offer {since:.0f} s ago (< {cooldown:.0f} s).")
    if state["event"]["type"] == "page_dwell":
        dwell = state.get("time_on_page_s") or state["event"].get("seconds", 0)
        if dwell < state.get("min_dwell_s", settings.proactive_dwell_s):  # earliest moment to interrupt a reader
            return GateDecision("stay_silent", None, f"{dwell:.0f} s on the page is normal reading.")
    if ink == "marking":  # reading with a pen: offer to explain, never check it as a solution
        return GateDecision("offer_help_softly", "explain_marked_passage", "Marked printed text while reading.")
    if state["event"]["type"] == "handwriting_block_done":
        lines = state["event"].get("lines", 0)
        if lines < MIN_HANDWRITING_LINES:  # check-my-work verifies steps between lines: nothing to check yet
            return GateDecision("stay_silent", None, f"Only {lines} handwritten line(s): not a solution yet.")
    return None


def decide_by_rules(state: dict) -> GateDecision:
    """Cheap, explainable rules over the compact state (the same dict the eval scenarios use).

    state: event {type, page, seconds?, lines?}, time_on_page_s, last_quiz {correct, topic} | None,
    weak_topics, page_topics?, seconds_since_last_offer | None, offers_dismissed_on_page?
    """
    event = state["event"]
    kind = event["type"]
    since = state.get("seconds_since_last_offer")
    if (blocked := precheck(state)) is not None:
        return blocked

    if kind == "quiz_answered":
        quiz = state.get("last_quiz") or {}
        if quiz.get("correct") is False:
            return GateDecision("step_in_now", "review_weak_topic", f"Wrong quiz answer on {quiz.get('topic')}.")
        return GateDecision("stay_silent", None, "Correct quiz answer.")

    if kind == "handwriting_block_done":
        lines = event.get("lines", 0)
        return GateDecision("step_in_now", "check_handwritten_work", f"Finished a {lines}-line handwritten block.")

    if kind == "page_dwell":
        dwell = state.get("time_on_page_s") or event.get("seconds", 0)
        weak_here = set(state.get("weak_topics") or []) & set(state.get("page_topics") or [])
        if weak_here:
            return GateDecision("offer_help_softly", "review_weak_topic",
                                f"{dwell:.0f} s on a page about a weak topic ({', '.join(sorted(weak_here))}).")
        if since is not None:
            return GateDecision("offer_help_softly", "ask_quick_check_question",
                                f"{dwell:.0f} s on the page after earlier help: check understanding.")
        return GateDecision("offer_help_softly", "explain_current_passage", f"{dwell:.0f} s without moving on.")

    return GateDecision("stay_silent", None, f"No rule for {kind}.")


JEV_QUESTIONS = {
    "intervention": {"type": "choice", "criteria": {
        "stay_silent": "The student is reading or working normally; interrupting would be annoying.",
        "offer_help_softly": "The student may be stuck; offer help with a small margin note they can ignore.",
        "step_in_now": "Help right away: only after a wrong quiz answer or a finished handwritten solution.",
    }},
    "help_kind": {"type": "choice", "criteria": {
        "check_handwritten_work": "Check the solution the student just wrote by hand.",
        "explain_current_passage": "Explain the passage of the page the student is looking at.",
        "ask_quick_check_question": "Ask one short question to check understanding of the page.",
        "review_weak_topic": "Review a topic the student got wrong before.",
    }},
    "student_seems_stuck": {"type": "score", "criteria": [
        "0: clearly following along", "1: a little slow", "2: possibly stuck", "3: probably stuck", "4: clearly stuck",
    ]},
}


class JevDecider:
    """Jev (TypeSafe's decision model) through OpenRouter's decisions endpoint; rules as the safety net.

    The rules decide whenever Jev is slow (> 1.5 s), fails, or is unsure (confidence < 0.6), and the I4
    precheck always runs first. Jev never picks step_in_now outside SCOPE 3.4's events.
    """

    def __init__(self, api_key: str, model: str, base_url: str, timeout: float = JEV_TIMEOUT_S,
                 client: httpx.AsyncClient | None = None) -> None:
        self.model, self.timeout = model, timeout
        self.url = base_url.rstrip("/") + "/v1/decisions"
        self.client = client or httpx.AsyncClient(headers={"Authorization": f"Bearer {api_key}"})

    async def _ask(self, state: dict) -> dict:
        r = await self.client.post(self.url, json={"model": self.model, "state": state, "questions": JEV_QUESTIONS},
                                   timeout=self.timeout)
        r.raise_for_status()
        return r.json()["answers"]

    async def __call__(self, state: dict) -> GateDecision:
        if (blocked := precheck(state)) is not None:
            return blocked
        rules = decide_by_rules(state)
        started = time.perf_counter()
        try:
            answers = await asyncio.wait_for(self._ask(state), self.timeout)
        except Exception as e:  # timeout, HTTP or parse error: degrade, never block
            rules.detail = {"jev_error": f"{type(e).__name__}: {e}"[:200]}
            rules.rationale += " (Jev unavailable; rules decided.)"
            return rules
        ms = int((time.perf_counter() - started) * 1000)
        iv, hk = answers["intervention"], answers["help_kind"]
        detail = {
            "jev_ms": ms,
            "jev_intervention": iv["probabilities"],
            "jev_help_kind": hk["probabilities"],
            "jev_stuck": answers.get("student_seems_stuck", {}).get("score"),
        }
        if iv["confidence"] < JEV_MIN_CONFIDENCE:
            rules.detail = {**detail, "jev_choice": iv["choice"], "jev_confidence": iv["confidence"]}
            rules.rationale += f" (Jev unsure: {iv['choice']} at confidence {iv['confidence']:.2f}; rules decided.)"
            return rules
        choice = iv["choice"]
        if choice == "step_in_now" and state["event"]["type"] not in STEP_IN_EVENTS:
            choice = "offer_help_softly"
        help_kind = hk["choice"] if choice != "stay_silent" else None
        p = iv["probabilities"][iv["choice"]]
        return GateDecision(choice, help_kind, f"Jev: {iv['choice']} ({p:.0%})" + (f", {help_kind}" if help_kind else ""),
                            source="jev", confidence=iv["confidence"], detail=detail)


Decide = Callable[[dict], Awaitable[GateDecision]]


async def _rules_only(state: dict) -> GateDecision:
    return decide_by_rules(state)


def default_decider() -> Decide:
    if settings.jev_enabled and settings.openrouter_api_key:
        return JevDecider(settings.openrouter_api_key, settings.jev_model, settings.openrouter_base_url)
    return _rules_only


@dataclass
class _Offer:
    offer_id: str
    element_id: str
    help_kind: str
    page: int | None
    goal: str
    at: Point | None = None


@dataclass
class _DocState:
    last_offer_at: float | None = None
    last_quiz: dict | None = None
    dismissed_on_page: dict[int, int] = field(default_factory=dict)
    offers: dict[str, _Offer] = field(default_factory=dict)


class TriggerGate:
    def __init__(self, turns: TurnManager, decisions: DecisionLog, docs: DocumentSource,
                 clock: Callable[[], float] = time.monotonic, decide: Decide | None = None,
                 learner: Learner | None = None) -> None:
        self.turns, self.decisions, self.docs, self.clock = turns, decisions, docs, clock
        self.decide = decide or default_decider()
        self.learner = learner
        self._docs: dict[str, _DocState] = {}

    # -------------------------------------------------------------- state

    def _doc(self, doc_id: str) -> _DocState:
        return self._docs.setdefault(doc_id, _DocState())

    def state_for(self, event: EventContext) -> dict:
        st = self._doc(event.doc_id)
        page = getattr(event, "page", None) or (event.visible_pages[0] if event.visible_pages else None)
        ev: dict = {"type": event.type, "page": page}
        if isinstance(event, PageDwellEvent):
            # The client sends page_dwell only after this long without scrolling, mouse, typing or drawing.
            ev["seconds"] = event.seconds
            ev["seconds_without_any_input"] = event.seconds
        if isinstance(event, HandwritingBlockDoneEvent):
            by_id = {e.id: e for e in event.elements_summary}
            boxes = [r for i in event.element_ids if i in by_id and by_id[i].author == "user"
                     for r, _ in ink_rows(by_id[i])]
            ev["lines"] = len(cluster_lines(boxes)) if boxes else 0
        since = None if st.last_offer_at is None else self.clock() - st.last_offer_at
        return {
            "event": ev,
            "time_on_page_s": event.seconds if isinstance(event, PageDwellEvent) else None,
            "last_quiz": None,  # filled in handle() from the latest graded quiz
            "weak_topics": [],  # filled in handle() from the learner model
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
        started = time.perf_counter()
        state = self.state_for(event)
        if self.learner is not None:
            state["weak_topics"] = await weak_topics(self.learner, event.doc_id)
        state["last_quiz"] = self._doc(event.doc_id).last_quiz
        marked: list[Word] = []
        if isinstance(event, HandwritingBlockDoneEvent):
            ink, marked = await self._ink(event)
            state["event"].update(ink=ink, marked_words=len(marked))
        decision = await self.decide(state)
        latency_ms = int((time.perf_counter() - started) * 1000)
        self.decisions.record(
            event.doc_id, trigger=event.type, options=INTERVENTIONS, chosen=decision.intervention,
            confidence=decision.confidence, rationale=decision.rationale, latency_ms=latency_ms,
            payload={"source": decision.source, "help_kind": decision.help_kind, "state": state, **decision.detail},
        )
        if decision.intervention == "stay_silent" or decision.help_kind is None:
            return
        page = state["event"]["page"]
        if decision.help_kind == "explain_marked_passage":
            goal = marked_goal(page, state["event"]["ink"], marked)
        else:
            goal = GOALS[decision.help_kind].format(page=page, topics=", ".join(state["weak_topics"]) or "-")
        self._doc(event.doc_id).last_offer_at = self.clock()
        if decision.intervention == "step_in_now":
            anchor = None
            if isinstance(event, HandwritingBlockDoneEvent):  # beside the work it is about
                anchor = Point(x=event.bbox.x + event.bbox.width + 24, y=event.bbox.y)
            self.turns.try_start_proactive(event.doc_id, request=event, goal=goal, trigger=event.type,
                                           anchor=anchor)
        else:
            await self._offer(event, decision.help_kind, page, goal)

    async def _ink(self, event: HandwritingBlockDoneEvent) -> tuple[str, list[Word]]:
        """Is this block written work, or marks on the printed text (classify_ink)?"""
        by_id = {e.id: e for e in event.elements_summary}
        strokes = [r for i in event.element_ids if i in by_id and by_id[i].author == "user"
                   for r, _ in ink_rows(by_id[i])]
        words: list[Word] = []
        for n in ([event.page] if event.page else event.visible_pages[:3]):
            layout = await self.docs.page_layout(event.doc_id, n)
            if layout is not None:
                words += layout.words
        return classify_ink(strokes, words) if strokes and words else ("solution", [])

    async def _offer(self, event: EventContext, help_kind: str, page: int | None, goal: str) -> None:
        at = await self._offer_at(event, page)
        offer = _Offer(f"off-{uuid.uuid4().hex[:8]}", ai_id(), help_kind, page, goal, at)
        self._doc(event.doc_id).offers[offer.offer_id] = offer
        cmd = OfferCommand(command_id=command_id(), cmd="offer", offer_id=offer.offer_id, id=offer.element_id,
                           text=OFFER_TEXT[help_kind], at=at)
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
        self.turns.start(event.doc_id, "offer", request=event, goal=offer.goal, anchor=offer.at)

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

    # -------------------------------------------------------------- quiz results

    async def quiz_answered(self, doc_id: str, page: int | None, graded: list[dict], card: Rect | None = None) -> None:
        """Graded answers come from the quiz endpoint (SCOPE 4.3), not from the client.

        graded: [{question_id, prompt, topic, answer, correct (bool|None), feedback, evidence_id}]
        Answering is the student's own action, so the I4 cooldown does not apply here.
        """
        wrong = [g for g in graded if g["correct"] is False]
        topic = (wrong or graded)[0]["topic"] if graded else None
        self._doc(doc_id).last_quiz = {"correct": not wrong, "topic": topic}
        state = {
            "event": {"type": "quiz_answered", "page": page},
            "time_on_page_s": None,
            "last_quiz": self._doc(doc_id).last_quiz,
            "weak_topics": await weak_topics(self.learner, doc_id) if self.learner is not None else [],
            "seconds_since_last_offer": None,
        }
        started = time.perf_counter()
        decision = await self.decide(state)
        self.decisions.record(
            doc_id, trigger="quiz_answered", options=INTERVENTIONS, chosen=decision.intervention,
            confidence=decision.confidence, rationale=decision.rationale,
            latency_ms=int((time.perf_counter() - started) * 1000),
            payload={"source": decision.source, "help_kind": decision.help_kind, "state": state, **decision.detail},
        )
        if decision.intervention == "stay_silent":
            return
        rows = "\n".join(
            f"- {g['question_id']} ({g['topic']}): {g['prompt']} | student: {g['answer']!r} | "
            + ("right" if g["correct"] else "WRONG" if g["correct"] is False else "not graded")
            + (f" | evidence {g['evidence_id']}" if g.get("evidence_id") else "")
            + (f" | source {g['source']}" if g.get("source") else "")
            for g in graded
        )
        beside = None
        if card is not None:  # the column right of the card: notes on wrong answers go there (write_text)
            beside = Rect(x=card.x + card.width + QUIZ_NOTE_GAP, y=card.y, width=geo.MARGIN_WIDTH,
                          height=max(card.height, QUIZ_NOTE_MIN_H))
        where = (
            "write that hint beside the quiz card with write_text (leave out near_anchor_text; start the note "
            "with the question number, e.g. \"2) …\")" if beside else "give that hint"
        )
        goal = (
            "The student just submitted the quiz; the quiz card already shows right/wrong. Results:\n" + rows
            + f"\nFor each wrong answer, {where}: the first rung of the hint ladder, never the answer. Also "
            "highlight its source phrase on the page. If it is unclear whether a wrong answer is a misconception or a slip, call "
            "record_hypotheses with its evidence id and ask ONE discriminating question."
        )
        self.turns.start(doc_id, "quiz", goal=goal,
                         anchor=Point(x=beside.x, y=beside.y) if beside else None, free_area=beside)
