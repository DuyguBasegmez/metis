"""Wire contract between frontend and backend. Owner: B.

Source of truth for SCOPE-v2.md section 4. The frontend types (frontend/src/contracts.ts)
are generated from these models: run `npm run gen:contracts` in frontend/.
Change these only in a commit starting with `contract:` and tell the team.

All coordinates are absolute canvas units (1 unit = 1 PDF point, y grows downward).
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, RootModel

# ---------------------------------------------------------------- geometry & style


class Rect(BaseModel):
    x: float
    y: float
    width: float
    height: float


class Point(BaseModel):
    x: float
    y: float


Color = Literal["ink", "red", "orange", "blue", "green", "purple"]
HighlightColor = Literal["hl_yellow", "hl_green", "hl_pink"]

# ---------------------------------------------------------------- documents & scene (4.3)


class DocumentSummary(BaseModel):
    id: str
    title: str
    page_count: int
    created_at: str


class Page(BaseModel):
    n: int = Field(description="1-based page number")
    width: float
    height: float
    canvas_x: float
    canvas_y: float
    image_url: str


class Document(DocumentSummary):
    pages: list[Page]


class Scene(BaseModel):
    elements: list[dict] = Field(description="Raw Excalidraw elements; page images not included in files")
    updated_at: str | None = None


# ---------------------------------------------------------------- client -> backend (4.4)


class ElementSummary(BaseModel):
    id: str
    type: str
    author: Literal["ai", "user"]
    bbox: Rect
    text: str | None = None


class EventContext(BaseModel):
    doc_id: str
    visible_pages: list[int]
    viewport: Rect
    selected_element_ids: list[str] = []
    elements_summary: list[ElementSummary] = []
    viewport_png: str | None = Field(
        default=None, description="Base64 PNG without data: prefix, long side <= 1568 px"
    )


class ChatRequest(EventContext):
    message: str
    ask_at: Point | None = Field(
        default=None,
        description="Where on the canvas the user opened the ask box. Place drawings for this turn near it",
    )


class PageDwellEvent(EventContext):
    type: Literal["page_dwell"]
    page: int
    seconds: float


class HandwritingBlockDoneEvent(EventContext):
    type: Literal["handwriting_block_done"]
    element_ids: list[str]
    bbox: Rect
    page: int | None = None


class OfferAcceptedEvent(EventContext):
    type: Literal["offer_accepted"]
    offer_id: str


class OfferDismissedEvent(EventContext):
    type: Literal["offer_dismissed"]
    offer_id: str


class MetisEvent(RootModel):
    root: Annotated[
        Union[PageDwellEvent, HandwritingBlockDoneEvent, OfferAcceptedEvent, OfferDismissedEvent],
        Field(discriminator="type"),
    ]


class TurnAccepted(BaseModel):
    turn_id: str


class EventAccepted(BaseModel):
    accepted: bool = True


# ---------------------------------------------------------------- quiz (4.6)


class QuizQuestion(BaseModel):
    question_id: str
    kind: Literal["multiple_choice", "short_answer"]
    prompt: str
    choices: list[str] | None = None
    page_refs: list[int] = []


class Quiz(BaseModel):
    quiz_id: str
    questions: list[QuizQuestion]


class QuizAnswer(BaseModel):
    question_id: str
    answer: str


class QuizAnswers(BaseModel):
    answers: list[QuizAnswer]
    card: Rect | None = Field(
        default=None,
        description="Where the quiz card is on the canvas (scene units). Metis writes its notes on wrong "
        "answers in a column beside it.",
    )


class QuizQuestionResult(BaseModel):
    question_id: str
    attempt_id: str
    correct: bool
    feedback: str
    page_refs: list[int] = []


class QuizResult(BaseModel):
    results: list[QuizQuestionResult]


# ---------------------------------------------------------------- UI commands (4.5)


class CommandBase(BaseModel):
    command_id: str
    animate: bool = True


class HighlightCommand(CommandBase):
    cmd: Literal["highlight"]
    ids: list[str] = Field(description="ids[i] belongs to rects[i]")
    rects: list[Rect] = Field(description="One rect per text line")
    color: HighlightColor = "hl_yellow"


class AnnotateNote(BaseModel):
    id: str
    text: str
    at: Point = Field(description="Top-left of the note, placed in the margin lane by the backend")


class AnnotateCommand(CommandBase):
    cmd: Literal["annotate"]
    kind: Literal["circle", "underline", "box"]
    target: Rect
    severity: Literal["mistake", "unverified", "note"]
    mark_id: str
    note: AnnotateNote | None = None
    arrow_id: str | None = Field(default=None, description="If set, draw an arrow from the note to the target")


class WriteTextCommand(CommandBase):
    cmd: Literal["write_text"]
    id: str
    text: str
    at: Point
    size: Literal["s", "m", "l"] = "m"
    color: Color = "ink"


class DrawDiagramCommand(CommandBase):
    cmd: Literal["draw_diagram"]
    id: str
    mermaid: str
    at: Point


class PanToCommand(CommandBase):
    cmd: Literal["pan_to"]
    rect: Rect


class EraseCommand(CommandBase):
    cmd: Literal["erase"]
    ids: list[str]


class OfferCommand(CommandBase):
    cmd: Literal["offer"]
    offer_id: str
    id: str
    text: str
    at: Point


class QuizCommand(CommandBase):
    cmd: Literal["quiz"]
    quiz: Quiz


class UICommand(RootModel):
    root: Annotated[
        Union[
            HighlightCommand,
            AnnotateCommand,
            WriteTextCommand,
            DrawDiagramCommand,
            PanToCommand,
            EraseCommand,
            OfferCommand,
            QuizCommand,
        ],
        Field(discriminator="cmd"),
    ]


# ---------------------------------------------------------------- decision log & learner model


class DecisionLogEntry(BaseModel):
    id: str
    ts: str
    trigger: str
    options: list[str] = []
    chosen: str
    confidence: float | None = None
    rationale: str = ""
    tools_called: list[str] = []
    latency_ms: int | None = None


class Hypothesis(BaseModel):
    id: str
    text: str
    prob: float
    status: Literal["open", "confirmed", "rejected"]


class EvidenceItem(BaseModel):
    """One observation behind a topic's mastery: a graded quiz answer, a checked line, a diagnostic answer."""

    id: str
    kind: Literal["quiz", "check", "diagnostic"]
    correct: bool
    note: str | None = None
    ts: str


class TopicState(BaseModel):
    topic_id: str
    name: str
    page_refs: list[int] = []
    p_mastery: float
    n_obs: int
    hypotheses: list[Hypothesis] = []
    evidence: list[EvidenceItem] = Field(default=[], description="The most recent evidence, newest first (at most 5)")


class LearnerModel(BaseModel):
    topics: list[TopicState]


# ---------------------------------------------------------------- stream events (4.5)
# Sent on GET /api/stream as `event: <name>` + `data: <json of the matching model>`.


class TurnStartEvent(BaseModel):
    turn_id: str
    cause: Literal["chat", "proactive", "offer", "quiz"]
    goal: str | None = None


class TextDeltaEvent(BaseModel):
    turn_id: str
    text: str


class ToolStatusEvent(BaseModel):
    turn_id: str
    tool: str
    status: Literal["started", "done", "error"]
    label: str


class UIEvent(BaseModel):
    turn_id: str
    command: UICommand


class DecisionEvent(BaseModel):
    entry: DecisionLogEntry


class DoneEvent(BaseModel):
    turn_id: str


class ErrorEvent(BaseModel):
    turn_id: str | None = None
    message: str


STREAM_EVENTS: dict[str, type[BaseModel]] = {
    "turn_start": TurnStartEvent,
    "text_delta": TextDeltaEvent,
    "tool_status": ToolStatusEvent,
    "ui": UIEvent,
    "decision": DecisionEvent,
    "done": DoneEvent,
    "error": ErrorEvent,
}

# ---------------------------------------------------------------- verifier (4.8, backend-internal)


class Transition(BaseModel):
    i: int = Field(
        description="1-based number of the line this step arrives at. i = 1 is problem → line 1 (only when a "
        "problem was given); i = k ≥ 2 is line k-1 → line k. A red mark goes on line i."
    )
    status: Literal["equivalent", "implication_only", "not_equivalent", "unparsed"]
    method: Literal["symbolic", "numeric"] | None = Field(default=None, description="None when unparsed")


class VerifyResult(BaseModel):
    """Result of verify_steps(lines, kind, problem=None).

    - Unparsed line k: the steps into and out of k are `unparsed`; line k+1 is compared with the
      last line that parsed.
    - After an error, later lines are compared with the erroneous line, so only the line that
      made the mistake is `not_equivalent`.
    """

    transitions: list[Transition]
    first_error_line: int | None = Field(default=None, description="1-based line of the first not_equivalent step")


# ---------------------------------------------------------------- auth (added by C, see C-NOTLAR.md)


class AuthRequest(BaseModel):
    """POST /api/auth/signup and /api/auth/login. Rules (checked by the server): email up to 254
    chars, password 8-128 chars."""

    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class User(BaseModel):
    """The signed-in user: GET /api/auth/me, and the answer to signup/login."""

    id: str
    email: str


# Every model exported to TypeScript.
EXPORTED: list[type[BaseModel]] = [
    Rect, Point, DocumentSummary, Page, Document, Scene,
    ElementSummary, EventContext, ChatRequest, MetisEvent, TurnAccepted, EventAccepted,
    Quiz, QuizAnswers, QuizResult, UICommand, DecisionLogEntry, LearnerModel, AuthRequest, User,
    *STREAM_EVENTS.values(),
]
