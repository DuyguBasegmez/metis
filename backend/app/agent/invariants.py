"""Owner: B. Invariant layer (SCOPE-v2.md 2.1): rules enforced in code, not by the prompt.

Each rule is a Guard wrapped around a tool with `guarded(tool, *guards)`. Tools stay rule-free.
- `before` may rewrite the arguments, add a notice for the model, or refuse with ToolError.
- `after` may refuse the result with ToolError. The loop only emits UI commands from results
  that every guard accepted, so a refused result never reaches the board.

Implemented here: I1 (VerifiedMistakesOnly), I5 element budget (ElementBudget) and the
command validator (CommandValidator). I3 and I4 join when learner-model writes and offers land.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from app.agent import geometry as geo
from app.agent.checks import CheckRegistry
from app.contracts.models import Point, Rect, UICommand
from app.tools.base import Tool, ToolError, ToolResult
from app.tools.doc_source import DocumentSource

if TYPE_CHECKING:
    from app.agent.turns import TurnCtx


class Guard:
    async def before(self, args: Any, ctx: TurnCtx) -> tuple[Any, str | None]:
        return args, None

    async def after(self, result: ToolResult, ctx: TurnCtx) -> ToolResult:
        return result


class GuardedTool:
    """Looks like the wrapped tool to the loop (same name, description, schema)."""

    def __init__(self, tool: Tool, guards: list[Guard]) -> None:
        self.tool = tool
        self.guards = guards
        self.name: str = tool.name
        self.description: str = tool.description
        self.input_model: type[BaseModel] = tool.input_model
        self.status_label: str = getattr(tool, "status_label", tool.name)

    async def run(self, args: Any, ctx: TurnCtx) -> ToolResult:
        notices = []
        for g in self.guards:
            args, notice = await g.before(args, ctx)
            if notice:
                notices.append(notice)
        result = await self.tool.run(args, ctx)
        for g in self.guards:
            result = await g.after(result, ctx)
        if notices:
            result = result.model_copy(update={"model_text": " ".join([*notices, result.model_text])})
        return result


def guarded(tool: Tool, *guards: Guard) -> GuardedTool:
    return GuardedTool(tool, list(guards))


# ------------------------------------------------------------------ I1


class VerifiedMistakesOnly(Guard):
    """I1: a red `mistake` mark needs the Verifier to have found that line `not_equivalent`.

    - mistake without a check target         → refused (use note / unverified)
    - line `not_equivalent`                  → allowed
    - line `unparsed` / `implication_only`   → downgraded to orange `unverified`
    - line `equivalent`                      → refused for mistake and unverified: it is correct
    """

    def __init__(self, checks: CheckRegistry) -> None:
        self.checks = checks

    async def before(self, args, ctx):
        if getattr(args, "check_id", None) is None:
            if args.severity == "mistake":
                raise ToolError(
                    "A 'mistake' mark needs a verified line: pass check_id and line_idx from a check-my-work "
                    "result. Otherwise use severity 'note' or 'unverified'."
                )
            return args, None
        rec = await self.checks.get(ctx.doc_id, args.check_id)
        if rec is None:
            return args, None  # the tool reports the unknown check_id
        status = rec.line_status.get(args.line_idx)
        if status == "equivalent" and args.severity in ("mistake", "unverified"):
            raise ToolError(f"The Verifier found line {args.line_idx} correct. Do not mark it as wrong.")
        if args.severity == "mistake" and status != "not_equivalent":
            reason = status or "no verifier result"
            return (
                args.model_copy(update={"severity": "unverified"}),
                f"I1: line {args.line_idx} is '{reason}', not a verified error, so the mark was drawn as orange "
                f"'unverified' instead of red.",
            )
        return args, None


# ------------------------------------------------------------------ I5 elements


def created_ids(cmd: UICommand) -> list[str]:
    c = cmd.root
    match c.cmd:
        case "highlight":
            return list(c.ids)
        case "annotate":
            return [i for i in (c.mark_id, c.note.id if c.note else None, c.arrow_id) if i]
        case "write_text" | "draw_diagram" | "offer":
            return [c.id]
    return []


class ElementBudget(Guard):
    """I5: at most `limit` canvas elements per turn. Records accepted ids for erase checks."""

    def __init__(self, limit: int = 25) -> None:
        self.limit = limit

    async def after(self, result, ctx):
        new = [i for cmd in result.ui_commands for i in created_ids(cmd)]
        used = ctx.state.setdefault("created_ids", [])
        if len(used) + len(new) > self.limit:
            raise ToolError(
                f"Element budget for this turn is used up ({len(used)}/{self.limit}). Finish with what is on the board."
            )
        used.extend(new)
        return result


# ------------------------------------------------------------------ command validator


def _shapes(cmd: UICommand) -> list[Rect | Point]:
    c = cmd.root
    match c.cmd:
        case "highlight":
            return list(c.rects)
        case "annotate":
            return [c.target] + ([c.note.at] if c.note else [])
        case "write_text" | "draw_diagram" | "offer":
            return [c.at]
        case "pan_to":
            return [c.rect]
    return []


class CommandValidator(Guard):
    """Every coordinate must lie inside the document's canvas extents (+ slack); sizes positive."""

    def __init__(self, docs: DocumentSource) -> None:
        self.docs = docs

    async def after(self, result, ctx):
        if not result.ui_commands:
            return result
        layouts = await self.docs.layouts(ctx.doc_id)
        if not layouts:
            raise ToolError("This document has no pages yet, so nothing can be drawn on it.")
        ext = geo.canvas_extents(layouts)
        if getattr(ctx, "free_area", None) is not None:  # e.g. the column beside a graded quiz card
            ext = geo.union([ext, ctx.free_area])
        for cmd in result.ui_commands:
            if cmd.root.cmd == "highlight" and len(cmd.root.ids) != len(cmd.root.rects):
                raise ToolError("internal: highlight ids and rects differ in length")
            for s in _shapes(cmd):
                if isinstance(s, Rect) and (s.width <= 0 or s.height <= 0):
                    raise ToolError(f"internal: empty rect in {cmd.root.cmd}")
                if not geo.inside(s, ext):
                    raise ToolError(f"{cmd.root.cmd} would land outside the document area; target something on the pages.")
        return result
