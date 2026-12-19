"""Owner: B. Check-my-work tools (SCOPE-v2.md 3, 4.8, demo step 3).

check_handwritten_work: strokes → lines (deterministic) → cropped, numbered image → vision
transcription → C's Verifier → a CheckRecord the I1 guard reads. recheck_work: the student
corrects a misread line ("line 3 is x^2 - 4") and the Verifier runs again without vision.

Truth comes only from the Verifier; the model gets statuses, not opinions.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Awaitable, Callable, ClassVar

from pydantic import BaseModel, Field

from app.agent.checks import CheckRecord, CheckRegistry
from app.agent.handwriting import cluster_lines, crop_and_number, ink_rows, typed_lines
from app.agent.learning import Learner, observe
from app.contracts.models import EventContext, HandwritingBlockDoneEvent, Rect, VerifyResult
from app.tools.base import ToolError, ToolResult

if TYPE_CHECKING:
    from app.agent.turns import TurnCtx

Verify = Callable[..., Awaitable[VerifyResult]]  # verify_steps(lines, kind, problem=None)
Transcribe = Callable[[bytes, int | None], Awaitable[list[str]]]

BLOCK_MAX_AGE_S = 15 * 60
MAX_LINES = 12
HANDWRITING_TYPES = {"freedraw", "text", "line", "arrow"}

STATUS_TEXT = {
    "equivalent": "correct step (verified)",
    "implication_only": "only an implication (e.g. squaring): warn, do not call it wrong",
    "not_equivalent": "WRONG STEP (verified by the Verifier)",
    "unparsed": "could not verify (unreadable or not parseable)",
}


class HandwritingBlocks:
    """The latest `handwriting_block_done` event per document (from POST /api/events)."""

    def __init__(self) -> None:
        self._latest: dict[str, tuple[float, HandwritingBlockDoneEvent]] = {}

    def put(self, event: HandwritingBlockDoneEvent) -> None:
        self._latest[event.doc_id] = (time.monotonic(), event)

    def latest(self, doc_id: str) -> HandwritingBlockDoneEvent | None:
        item = self._latest.get(doc_id)
        if item is None or time.monotonic() - item[0] > BLOCK_MAX_AGE_S:
            return None
        return item[1]


@dataclass
class _Source:
    """Which strokes to read, and the screenshot they are in."""

    rows: list[tuple[Rect, str | None]]  # ink_rows: typed text carries its text, strokes do not
    viewport: Rect
    png: str
    how: str


def _inside(r: Rect, v: Rect) -> bool:
    return v.x <= r.x and v.y <= r.y and r.x + r.width <= v.x + v.width and r.y + r.height <= v.y + v.height


# The Verifier checks algebra. It cannot read calculus notation, and it reads "d/dx(x^3)" as d/d·x·x^3,
# which makes a correct derivative step look not_equivalent. Such lines go to it as unreadable (blank),
# so they can be orange ("could not verify") but never red (I1).
CALCULUS = re.compile(r"d\s*/\s*d[a-z]|\bdiff\b|\blim|∫|\bint\b|integral|Derivative|[a-zA-Z]'\s*\(|[a-zA-Z]′|dy|dx", re.I)


def verifiable(line: str) -> str:
    """The line as sent to the Verifier: blank when it is unreadable or uses calculus notation."""
    return "" if line == "?" or CALCULUS.search(line) else line


def _verify_kind(lines: list[str]) -> str:
    return "equation" if all("=" in ln for ln in lines if ln != "?") else "expr"


def _report(rec: CheckRecord, result: VerifyResult, kind: str) -> str:
    rows = [f"check_id: {rec.check_id} ({kind}, {len(rec.transcription)} lines)"]
    if rec.problem:
        rows.append(f"Problem (line 1 is checked against it): {rec.problem}")
    rows.append("Lines as read and verified:")
    for i, line in enumerate(rec.transcription, start=1):
        status = rec.line_status.get(i)
        verdict = STATUS_TEXT[status] if status else "starting line (not checked; no problem given)"
        rows.append(f"{i}. {line}    → {verdict}")
    rows.append(f"first_error_line: {result.first_error_line}")
    rows.append(
        "Next: show the student what you read (\"Şunu okudum: …\") so they can correct a misreading. "
        "Mark lines with annotate(check_id, line_idx): severity 'mistake' only on WRONG STEP lines, "
        "'unverified' for lines that could not be verified. Then guide with the hint ladder; do not "
        "give the corrected line or the final answer unless asked."
    )
    return "\n".join(rows)


async def _record(checks: CheckRegistry, ctx: TurnCtx, page: int | None, rects: list[Rect], lines: list[str],
            result: VerifyResult, problem: str | None) -> CheckRecord:
    status = {t.i: t.status for t in result.transitions}
    return await checks.add(ctx.doc_id, page, rects, lines, status, problem)


class CheckWorkInput(BaseModel):
    element_ids: list[str] | None = Field(
        default=None,
        description="The student's elements that form the solution. Leave empty to use what the student "
        "selected, or else their latest handwriting block, or else their handwriting in view.",
    )
    problem: str | None = Field(
        default=None,
        description="If the student is solving a problem from the document, the problem's math as written "
        "there (e.g. '2x + 3 = 11'), so that line 1 is checked against it too. Omit if unsure.",
    )
    topic: str | None = Field(
        default=None,
        description="Short topic name of what the solution practises (e.g. 'Doğrusal denklemler'), reused "
        "across quizzes and checks, so the result counts as evidence in the learner model.",
    )


class CheckHandwrittenWork:
    name: ClassVar[str] = "check_handwritten_work"
    description: ClassVar[str] = (
        "Read the student's handwritten solution line by line and verify every step with a symbolic "
        "math checker. Returns what was read, a verdict per line and a check_id for annotate. Use it "
        "whenever the student asks you to check their work, before saying anything about correctness."
    )
    input_model: ClassVar[type[BaseModel]] = CheckWorkInput
    status_label: ClassVar[str] = "Çözümün okunuyor"

    def __init__(self, checks: CheckRegistry, blocks: HandwritingBlocks, transcribe: Transcribe, verify: Verify,
                 learner: Learner | None = None) -> None:
        self.checks, self.blocks, self.transcribe, self.verify = checks, blocks, transcribe, verify
        self.learner = learner

    async def _evidence(self, args: CheckWorkInput, ctx: TurnCtx, rec: CheckRecord) -> str:
        """The verified outcome as learner evidence (I3: ref = check_id). Nothing verified, nothing written."""
        statuses = set(rec.line_status.values())
        if self.learner is None or not args.topic or not statuses - {"unparsed"}:
            return ""
        wrong = [i for i, s in sorted(rec.line_status.items()) if s == "not_equivalent"]
        note = f"checked work: line {wrong[0]} wrong" if wrong else "checked work: all verified steps correct"
        try:
            obs = await observe(self.learner, ctx.doc_id, args.topic, [], "check", rec.check_id, not wrong, note)
        except ValueError:  # unknown document in the learner model (e.g. tests): the check itself still stands
            return ""
        return (f"\nLearner evidence {obs.evidence_id} on {args.topic!r} (mastery now {obs.p_mastery:.0%}); "
                "use it for record_hypotheses if the cause of the mistake is unclear.")

    def _source(self, args: CheckWorkInput, ctx: TurnCtx) -> _Source:
        req = ctx.request if isinstance(ctx.request, EventContext) else None
        block = self.blocks.latest(ctx.doc_id)
        if req is None and block is None:
            raise ToolError("There is no view of the board in this turn.")

        def boxes(source: EventContext, ids: list[str]) -> list[tuple[Rect, str | None]]:
            by_id = {e.id: e for e in source.elements_summary}
            missing = [i for i in ids if i not in by_id]
            if missing:
                raise ToolError(f"Unknown element ids {missing}.")
            return [row for i in ids if by_id[i].author == "user" for row in ink_rows(by_id[i])]

        if args.element_ids:
            src = req or block
            return _Source(boxes(src, args.element_ids), src.viewport, src.viewport_png or "", "given elements")
        if req is not None:
            selected = [i for i in req.selected_element_ids if not i.startswith("ai-")]
            if selected:
                return _Source(boxes(req, selected), req.viewport, req.viewport_png or "", "selection")
        if block is not None and block.viewport_png:
            return _Source(boxes(block, block.element_ids), block.viewport, block.viewport_png, "latest handwriting")
        if req is not None:
            mine = [row for e in req.elements_summary
                    if e.author == "user" and e.type in HANDWRITING_TYPES and _inside(e.bbox, req.viewport)
                    for row in ink_rows(e)]
            return _Source(mine, req.viewport, req.viewport_png or "", "handwriting in view")
        raise ToolError("No handwriting found.")

    async def run(self, args: CheckWorkInput, ctx: TurnCtx) -> ToolResult:
        src = self._source(args, ctx)
        if not src.rows:
            raise ToolError("No handwritten lines found. Ask the student to write or select their solution.")
        rects = cluster_lines([r for r, _ in src.rows])
        if len(rects) > MAX_LINES:
            raise ToolError(f"Found {len(rects)} lines; ask the student to select the solution (at most {MAX_LINES} lines).")
        lines = typed_lines(rects, src.rows)  # typed text is exact: no need to read it from the picture
        if lines is None:
            if not src.png:
                raise ToolError("No screenshot of the board is available for reading the handwriting.")
            try:
                image = crop_and_number(src.png, src.viewport, rects)
            except ValueError as e:
                raise ToolError(f"Could not cut the handwriting out of the screenshot: {e}.") from e
            lines = await self.transcribe(image, len(rects))
        kind = _verify_kind(lines)
        result = await self.verify([verifiable(ln) for ln in lines], kind, problem=args.problem)
        rec = await _record(self.checks, ctx, None, rects, lines, result, args.problem)
        n_err = sum(1 for s in rec.line_status.values() if s == "not_equivalent")
        label = f"{len(lines)} satır kontrol edildi" + (f", {n_err} hata" if n_err else ", hata yok")
        evidence = await self._evidence(args, ctx, rec)
        if set(rec.line_status.values()) <= {"unparsed"}:
            evidence += (
                "\nNo line could be read as math, so this is probably not a written solution (a question mark, "
                "an underline, a doodle). Do not annotate it as unverified. If the marks sit on printed text, "
                "the student is asking about that passage: explain it. Otherwise ask what they meant."
            )
        return ToolResult(model_text=f"Source: {src.how}.\n" + _report(rec, result, kind) + evidence, label=label,
                          evidence_ref=rec.check_id)


class Correction(BaseModel):
    line_idx: int = Field(ge=1)
    text: str = Field(description="The line as the student says it is written, plain-text math")


class RecheckInput(BaseModel):
    check_id: str
    corrections: list[Correction] = Field(min_length=1)


class RecheckWork:
    name: ClassVar[str] = "recheck_work"
    description: ClassVar[str] = (
        "The student says a line was misread (\"3. satır x^2 - 4\"): apply their corrections to a previous "
        "check and verify again. Returns a new check_id; use it for further annotations."
    )
    input_model: ClassVar[type[BaseModel]] = RecheckInput
    status_label: ClassVar[str] = "Düzeltmeyle tekrar kontrol ediliyor"

    def __init__(self, checks: CheckRegistry, verify: Verify) -> None:
        self.checks, self.verify = checks, verify

    async def run(self, args: RecheckInput, ctx: TurnCtx) -> ToolResult:
        old = await self.checks.get(ctx.doc_id, args.check_id)
        if old is None:
            raise ToolError(f"Unknown check_id {args.check_id!r}.")
        lines = list(old.transcription)
        for c in args.corrections:
            if c.line_idx > len(lines):
                raise ToolError(f"Check {args.check_id} has lines 1..{len(lines)}.")
            lines[c.line_idx - 1] = c.text.strip()
        kind = _verify_kind(lines)
        result = await self.verify([verifiable(ln) for ln in lines], kind, problem=old.problem)
        rec = await _record(self.checks, ctx, old.page, old.line_rects, lines, result, old.problem)
        return ToolResult(model_text=_report(rec, result, kind), label="Düzeltmeyle tekrar kontrol edildi",
                          evidence_ref=rec.check_id)
