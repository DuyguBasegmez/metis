"""Owner: B. Canvas tools: the agent's effectors (SCOPE-v2.md 4.5 UICommands).

The model names targets (text on a page, the student's elements, a checked handwritten line)
and these tools resolve them to canvas coordinates with app.agent.geometry. Rules such as I1
and the element budget are not here: they wrap these tools in app.agent.invariants.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Literal

import re

from pydantic import BaseModel, Field, field_validator, model_validator

from app.agent import geometry as geo
from app.agent.checks import CheckRegistry
from app.agent.ids import ai_id, command_id
from app.contracts.models import (
    AnnotateCommand,
    AnnotateNote,
    Color,
    EraseCommand,
    EventContext,
    HighlightColor,
    HighlightCommand,
    PanToCommand,
    Point,
    Rect,
    UICommand,
    WriteTextCommand,
)
from app.tools.base import ToolError, ToolResult
from app.tools.doc_source import DocumentSource, PageLayout

if TYPE_CHECKING:
    from app.agent.turns import TurnCtx


# ------------------------------------------------------------------ shared helpers


def _request(ctx: TurnCtx) -> EventContext | None:
    return ctx.request if isinstance(ctx.request, EventContext) else None


def occupied(ctx: TurnCtx) -> list[Rect]:
    """Rects to keep clear in the margin: elements on screen + what this turn already placed."""
    req = _request(ctx)
    on_screen = [e.bbox for e in req.elements_summary] if req else []
    return on_screen + ctx.state.setdefault("placed", [])


def ai_ids_known(ctx: TurnCtx) -> set[str]:
    req = _request(ctx)
    seen = {e.id for e in req.elements_summary if e.author == "ai"} if req else set()
    return seen | set(ctx.state.get("created_ids", []))


async def _layout(docs: DocumentSource, ctx: TurnCtx, page: int) -> PageLayout:
    layout = await docs.page_layout(ctx.doc_id, page)
    if layout is None:
        count = await docs.page_count(ctx.doc_id)
        raise ToolError(f"Page {page} does not exist; the document has {count} pages.")
    return layout


async def _layout_at(docs: DocumentSource, ctx: TurnCtx, r: Rect) -> PageLayout:
    """The page whose vertical range is nearest to the centre of `r`."""
    cy = r.y + r.height / 2
    layouts = await docs.layouts(ctx.doc_id)
    if not layouts:
        raise ToolError("This document has no pages yet.")
    return min(layouts, key=lambda lay: 0 if lay.canvas_y <= cy <= lay.canvas_y + lay.height
               else min(abs(cy - lay.canvas_y), abs(cy - lay.canvas_y - lay.height)))


REGION_NAMES = "top-left, top, top-right, left, center, right, bottom-left, bottom, bottom-right"


async def _figure(docs: DocumentSource, ctx: TurnCtx, fig_id: str):
    index = getattr(docs, "figures", None)
    fig = index and await index.get(ctx.doc_id, fig_id)
    if not fig:
        raise ToolError(f"Unknown figure {fig_id!r}. Use an id from <figures> or the document map (fig-<page>-<k>).")
    return fig


async def _anchor(docs: DocumentSource, ctx: TurnCtx, page: int, text: str, occurrence: int) -> tuple[PageLayout, geo.AnchorMatch]:
    layout = await _layout(docs, ctx, page)
    match = geo.find_anchor(layout, text, occurrence)
    if match is None:
        raise ToolError(
            f"Text {text!r} was not found on p.{page}. Copy a short exact phrase from that page's text "
            f"(get_page_text shows it) and try again."
        )
    return layout, match


def _occ_note(m: geo.AnchorMatch) -> str:
    return f" (occurrence {m.used} of {m.occurrences})" if m.occurrences > 1 else ""


def _ui(cmd) -> UICommand:
    return UICommand(root=cmd)


_LATEX = re.compile(r"\$|\\[A-Za-z]+")
CANVAS_TEXT_RULE = "Canvas text cannot render LaTeX: write plain Unicode (λ, x², −, ≠, √, ⇒) instead of $...$ or \\commands."


def _no_latex(value: str | None) -> str | None:
    """SCOPE-v2.md 4.5: canvas text (notes, write_text, offer) is plain Unicode."""
    if value is not None and _LATEX.search(value):
        raise ValueError(CANVAS_TEXT_RULE)
    return value


# ------------------------------------------------------------------ highlight


class HighlightInput(BaseModel):
    page: int = Field(ge=1, description="1-based page number")
    anchor_text: str = Field(min_length=1, description="Exact phrase from the page to highlight (a few words)")
    occurrence: int = Field(default=1, ge=1, description="Which occurrence, if the phrase appears more than once")
    color: HighlightColor = "hl_yellow"


class Highlight:
    name: ClassVar[str] = "highlight"
    description: ClassVar[str] = (
        "Highlight a phrase in the student's PDF, like a highlighter pen. Give the page and a short exact "
        "phrase copied from that page's text. Use it to point at the sentence you are talking about."
    )
    input_model: ClassVar[type[BaseModel]] = HighlightInput
    status_label: ClassVar[str] = "Vurgulanıyor"

    def __init__(self, docs: DocumentSource) -> None:
        self.docs = docs

    async def run(self, args: HighlightInput, ctx: TurnCtx) -> ToolResult:
        _, m = await _anchor(self.docs, ctx, args.page, args.anchor_text, args.occurrence)
        ids = [ai_id() for _ in m.rects]
        cmd = HighlightCommand(command_id=command_id(), cmd="highlight", ids=ids, rects=m.rects, color=args.color)
        return ToolResult(
            model_text=f"Highlighted {args.anchor_text!r} on p.{args.page}{_occ_note(m)}. Element ids: {', '.join(ids)}.",
            ui_commands=[_ui(cmd)],
            label=f"s.{args.page} vurgulandı",
        )


# ------------------------------------------------------------------ annotate


class AnnotateInput(BaseModel):
    kind: Literal["circle", "underline", "box"] = "circle"
    severity: Literal["mistake", "unverified", "note"] = Field(
        default="note",
        description="note = blue explanation. mistake = red, only for a handwritten line that a check found wrong "
        "(needs check_id and line_idx). unverified = orange 'check this?' mark.",
    )
    note: str | None = Field(
        default=None, description="Short handwritten margin note (plain Unicode, no LaTeX); an arrow points to the target"
    )
    page: int | None = Field(default=None, ge=1, description="With anchor_text: the page of the phrase")
    anchor_text: str | None = Field(default=None, description="Target a phrase in the PDF (exact words from the page)")
    occurrence: int = Field(default=1, ge=1)
    element_ids: list[str] | None = Field(default=None, description="Target the student's own drawings/text by element id")
    check_id: str | None = Field(default=None, description="Target a handwritten line from a check-my-work result")
    line_idx: int | None = Field(default=None, ge=1, description="With check_id: the 1-based line number")
    figure_id: str | None = Field(default=None, description="Target a picture or chart of the PDF (fig-<page>-<k>)")
    region: Literal["whole", "top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom",
                    "bottom-right"] = Field(
        default="whole", description="With figure_id: which ninth of the figure (3x3 grid), as seen in the image")

    @field_validator("note")
    @classmethod
    def _note_plain(cls, v: str | None) -> str | None:
        return _no_latex(v)

    @model_validator(mode="after")
    def _one_target(self):
        targets = [self.anchor_text is not None, bool(self.element_ids), self.check_id is not None,
                   self.figure_id is not None]
        if sum(targets) != 1:
            raise ValueError("give exactly one target: anchor_text (+page), element_ids, check_id (+line_idx) "
                             "or figure_id (+region)")
        if self.anchor_text is not None and self.page is None:
            raise ValueError("anchor_text needs page")
        if self.check_id is not None and self.line_idx is None:
            raise ValueError("check_id needs line_idx")
        return self


class Annotate:
    name: ClassVar[str] = "annotate"
    description: ClassVar[str] = (
        "Circle, underline or box something on the board, optionally with a short handwritten note in the "
        "margin and an arrow to it. Target exactly one of: a phrase in the PDF (page + anchor_text), the "
        "student's elements (element_ids), a handwritten line from a check (check_id + line_idx), or a "
        "picture/chart of the PDF (figure_id, optionally region: one ninth of it). "
        "Red 'mistake' marks are only allowed on lines a check found wrong."
    )
    input_model: ClassVar[type[BaseModel]] = AnnotateInput
    status_label: ClassVar[str] = "İşaretleniyor"

    def __init__(self, docs: DocumentSource, checks: CheckRegistry) -> None:
        self.docs = docs
        self.checks = checks

    @staticmethod
    def _label(args: AnnotateInput) -> str:
        if args.anchor_text is not None:
            return f"s.{args.page} işaretlendi"
        if args.element_ids:
            return "Çizimin işaretlendi"
        if args.figure_id:
            return f"s.{args.figure_id.split('-')[1] if args.figure_id.count('-') == 2 else '?'} şekil işaretlendi"
        return f"{args.line_idx}. satır işaretlendi"

    async def _target(self, args: AnnotateInput, ctx: TurnCtx) -> tuple[Rect, PageLayout, str]:
        if args.anchor_text is not None:
            layout, m = await _anchor(self.docs, ctx, args.page, args.anchor_text, args.occurrence)
            return geo.pad(geo.union(m.rects), 4), layout, f"{args.anchor_text!r} on p.{args.page}{_occ_note(m)}"
        if args.element_ids:
            req = _request(ctx)
            boxes = {e.id: e.bbox for e in req.elements_summary} if req else {}
            missing = [i for i in args.element_ids if i not in boxes]
            if missing:
                raise ToolError(f"Unknown element ids {missing}. Use ids from board_state.elements.")
            r = geo.pad(geo.union([boxes[i] for i in args.element_ids]), 6)
            return r, await _layout_at(self.docs, ctx, r), f"elements {', '.join(args.element_ids)}"
        if args.figure_id:
            fig = await _figure(self.docs, ctx, args.figure_id)
            r = geo.pad(fig.region(args.region), 4)
            part = "" if args.region == "whole" else f" ({args.region} part)"
            return r, await _layout(self.docs, ctx, fig.page), f"figure {fig.id}{part} on p.{fig.page}"
        rec = await self.checks.get(ctx.doc_id, args.check_id)
        if rec is None:
            raise ToolError(f"Unknown check_id {args.check_id!r}.")
        r = rec.rect(args.line_idx)
        if r is None:
            raise ToolError(f"Check {args.check_id} has lines 1..{len(rec.line_rects)}.")
        r = geo.pad(r, 6)
        return r, await _layout_at(self.docs, ctx, r), f"line {args.line_idx} of check {args.check_id}"

    async def run(self, args: AnnotateInput, ctx: TurnCtx) -> ToolResult:
        target, layout, what = await self._target(args, ctx)
        label = self._label(args)
        mark_id = ai_id()
        note = arrow_id = None
        if args.note:
            text = geo.wrap_text(args.note, "s")
            box = geo.text_box(text, "s")
            at = geo.place_in_margin(layout, target.y + target.height / 2, box, occupied(ctx))
            note = AnnotateNote(id=ai_id(), text=text, at=at)
            arrow_id = ai_id()
            ctx.state.setdefault("placed", []).append(Rect(x=at.x, y=at.y, width=box[0], height=box[1]))
        cmd = AnnotateCommand(
            command_id=command_id(), cmd="annotate", kind=args.kind, target=target, severity=args.severity,
            mark_id=mark_id, note=note, arrow_id=arrow_id,
        )
        ids = [i for i in (mark_id, note and note.id, arrow_id) if i]
        return ToolResult(
            model_text=f"Drew a {args.severity} {args.kind} on {what}. Element ids: {', '.join(ids)}.",
            ui_commands=[_ui(cmd)],
            label=label,
        )


# ------------------------------------------------------------------ write_text


class WriteTextInput(BaseModel):
    page: int = Field(ge=1, description="The page whose margin the text goes into")
    text: str = Field(min_length=1, description="Short handwritten text, a few lines, plain Unicode (no LaTeX)")
    near_anchor_text: str | None = Field(
        default=None,
        description="Place it beside this phrase printed in the PDF page (not the student's handwriting; "
        "for a note on a checked line use annotate with check_id)",
    )
    near_figure_id: str | None = Field(default=None, description="Place it beside this picture/chart (fig-<page>-<k>)")
    size: Literal["s", "m", "l"] = "m"
    color: Color = "blue"

    @field_validator("text")
    @classmethod
    def _text_plain(cls, v: str) -> str:
        return _no_latex(v)


class WriteText:
    name: ClassVar[str] = "write_text"
    description: ClassVar[str] = (
        "Write short handwritten text in the margin beside a page, e.g. a worked step, a formula or a "
        "reminder. Optionally place it next to a phrase of that page."
    )
    input_model: ClassVar[type[BaseModel]] = WriteTextInput
    status_label: ClassVar[str] = "Not yazılıyor"

    def __init__(self, docs: DocumentSource) -> None:
        self.docs = docs

    async def run(self, args: WriteTextInput, ctx: TurnCtx) -> ToolResult:
        free = getattr(ctx, "free_area", None)
        if free is not None and not args.near_anchor_text and not args.near_figure_id:
            return self._beside(args, ctx, free)
        if args.near_figure_id:
            fig = await _figure(self.docs, ctx, args.near_figure_id)
            layout = await _layout(self.docs, ctx, fig.page)
            near_y = fig.rect.y
        elif args.near_anchor_text:
            layout, m = await _anchor(self.docs, ctx, args.page, args.near_anchor_text, 1)
            near_y = m.rects[0].y
        else:
            layout = await _layout(self.docs, ctx, args.page)
            # beside the ask box, or where this turn's help belongs (accepted offer, finished handwriting)
            ask = getattr(ctx.request, "ask_at", None) or getattr(ctx, "anchor", None)
            on_page = ask is not None and layout.canvas_y <= ask.y <= layout.canvas_y + layout.height
            near_y = ask.y if on_page else layout.canvas_y + 80
        text = geo.wrap_text(args.text, args.size)
        box = geo.text_box(text, args.size)
        at = geo.place_in_margin(layout, near_y, box, occupied(ctx))
        ctx.state.setdefault("placed", []).append(Rect(x=at.x, y=at.y, width=box[0], height=box[1]))
        eid = ai_id()
        cmd = WriteTextCommand(command_id=command_id(), cmd="write_text", id=eid, text=text, at=at,
                               size=args.size, color=args.color)
        return ToolResult(model_text=f"Wrote text in the margin of p.{args.page}. Element id: {eid}.",
                          ui_commands=[_ui(cmd)], label=f"s.{args.page} kenarına not yazıldı")


    def _beside(self, args: WriteTextInput, ctx: TurnCtx, free: Rect) -> ToolResult:
        """Notes in the column beside a quiz card, one under the other."""
        text = geo.wrap_text(args.text, args.size)
        box = geo.text_box(text, args.size)
        placed = [r for r in ctx.state.setdefault("placed", []) if geo.inside(r, free)]
        y = max((r.y + r.height for r in placed), default=free.y - NOTE_STACK_GAP) + NOTE_STACK_GAP
        at = Point(x=free.x, y=y)
        ctx.state["placed"].append(Rect(x=at.x, y=at.y, width=box[0], height=box[1]))
        eid = ai_id()
        cmd = WriteTextCommand(command_id=command_id(), cmd="write_text", id=eid, text=text, at=at,
                               size=args.size, color=args.color)
        return ToolResult(model_text=f"Wrote the note beside the quiz card. Element id: {eid}.",
                          ui_commands=[_ui(cmd)], label="Testin yanına not yazıldı")


NOTE_STACK_GAP = 16.0

# ------------------------------------------------------------------ pan_to


class PanToInput(BaseModel):
    page: int = Field(ge=1)
    anchor_text: str | None = Field(default=None, description="Centre the view on this phrase of the page")
    figure_id: str | None = Field(default=None, description="Centre the view on this picture/chart (fig-<page>-<k>)")


class PanTo:
    name: ClassVar[str] = "pan_to"
    description: ClassVar[str] = (
        "Move the student's view to a page, or to a phrase on it. Use it before drawing on a page that is "
        "not in view, so the student sees what you do."
    )
    input_model: ClassVar[type[BaseModel]] = PanToInput
    status_label: ClassVar[str] = "Sayfaya gidiliyor"

    def __init__(self, docs: DocumentSource) -> None:
        self.docs = docs

    async def run(self, args: PanToInput, ctx: TurnCtx) -> ToolResult:
        if args.figure_id:
            fig = await _figure(self.docs, ctx, args.figure_id)
            rect = geo.view_rect(await _layout(self.docs, ctx, fig.page), fig.rect)
        elif args.anchor_text:
            layout, m = await _anchor(self.docs, ctx, args.page, args.anchor_text, 1)
            rect = geo.view_rect(layout, geo.union(m.rects))
        else:
            rect = geo.view_rect(await _layout(self.docs, ctx, args.page))
        cmd = PanToCommand(command_id=command_id(), cmd="pan_to", rect=rect)
        return ToolResult(model_text=f"Moved the view to p.{args.page}.", ui_commands=[_ui(cmd)],
                          label=f"s.{args.page} gösteriliyor")


# ------------------------------------------------------------------ erase


class EraseInput(BaseModel):
    ids: list[str] = Field(min_length=1, description="Ids of elements you drew earlier (ai-...)")


class Erase:
    name: ClassVar[str] = "erase"
    description: ClassVar[str] = "Erase drawings you made earlier, by element id. You can only erase your own (ai-...) elements."
    input_model: ClassVar[type[BaseModel]] = EraseInput
    status_label: ClassVar[str] = "Siliniyor"

    async def run(self, args: EraseInput, ctx: TurnCtx) -> ToolResult:
        known = ai_ids_known(ctx)
        bad = [i for i in args.ids if not i.startswith("ai-") or i not in known]
        if bad:
            raise ToolError(f"Cannot erase {bad}: only your own elements (ai-...) that are on the board.")
        cmd = EraseCommand(command_id=command_id(), cmd="erase", ids=args.ids)
        return ToolResult(model_text=f"Erased {len(args.ids)} element(s).", ui_commands=[_ui(cmd)], label="Silindi")
