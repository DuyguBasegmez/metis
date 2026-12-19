"""Owner: B. The Tutor: our own agent loop on the Messages API (SCOPE-v2.md 2, 4.7).

One turn = model call → (tool calls → tool results → model call)* → final text.
- The model decides which tools to call; the loop only runs them and enforces budgets (I5).
- History is append-only. Whenever the loop stops after an assistant message that contains
  tool_use blocks, it appends matching error tool_results so the next request stays valid.
- Every turn ends with one decision-log record (usage, cost, tools, budget hits) for the eval.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import anthropic
from anthropic.types import Message
from pydantic import ValidationError

from app.agent.decision_log import DecisionLog
from app.agent.history import ConversationStore
from app.agent.doc_map import DocumentMaps
from app.agent.reflection import NoteStore, Reflector, notes_for_context
from app.agent.learning import Learner, learner_context
from app.agent.llm import LLM
from app.agent.prompts import SYSTEM_PROMPT, user_turn_content
from app.agent.turns import TurnCtx, TurnError
from app.contracts.models import ChatRequest, EventContext
from app.tools.base import Tool, ToolError, tool_schema
from app.tools.doc_source import DocumentSource, PageText

log = logging.getLogger(__name__)

MAX_CONTEXT_PAGES = 3


@dataclass(frozen=True)
class Budgets:
    """I5: per-turn limits. If one runs out, stop and send what is ready."""

    max_tool_calls: int = 12
    max_seconds: float = 45.0


@dataclass
class TurnStats:
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None
    stop_reasons: list[str] = field(default_factory=list)
    tools_called: list[str] = field(default_factory=list)
    tool_errors: int = 0
    budget_hit: str | None = None  # "tool_calls" | "time"

    def add(self, msg: Message) -> None:
        u = msg.usage
        self.model_calls += 1
        self.input_tokens += u.input_tokens or 0
        self.output_tokens += u.output_tokens or 0
        self.cache_read_tokens += u.cache_read_input_tokens or 0
        self.cache_write_tokens += u.cache_creation_input_tokens or 0
        cost = getattr(u, "cost", None)  # reported by OpenRouter; absent on the direct API
        if cost is not None:
            self.cost_usd = (self.cost_usd or 0.0) + float(cost)
        self.stop_reasons.append(msg.stop_reason or "unknown")


# $ per 1M tokens (input, output). Cache reads 0.05x input, 5-min cache writes 1.25x input.
# Used only when the provider does not report cost (OpenRouter omits it on streamed responses).
PRICES = {"haiku-5": (0.10, 0.50), "sonnet-5": (2.0, 10.0), "opus-5": (4.0, 20.0)}  # 5.5 generation


def estimate_cost(model: str | None, stats: "TurnStats") -> float | None:
    # "claude-opus-5-5" and "anthropic/claude-opus-5.5" both contain "opus-5"
    key = next((k for k in PRICES if model and k in model), None)
    if key is None:
        return None
    inp, out = PRICES[key]
    return (
        stats.input_tokens * inp
        + stats.cache_read_tokens * inp * 0.05
        + stats.cache_write_tokens * inp * 1.25
        + stats.output_tokens * out
    ) / 1_000_000


def _error_result(tool_use_id: str, message: str) -> dict:
    return {"type": "tool_result", "tool_use_id": tool_use_id, "is_error": True, "content": message}


class Tutor:
    def __init__(
        self,
        llm: LLM,
        tools: list[Tool],
        docs: DocumentSource,
        history: ConversationStore,
        decisions: DecisionLog,
        budgets: Budgets = Budgets(),
        clock: Callable[[], float] = time.monotonic,
        learner: Learner | None = None,
        notes: NoteStore | None = None,
        reflector: Reflector | None = None,
    ) -> None:
        self.llm = llm
        self.tools = {t.name: t for t in tools}
        self.tool_defs = [tool_schema(t) for t in tools]  # fixed order → cache-stable prefix
        self.docs = docs
        self.history = history
        self.learner = learner  # None in tests that don't need it
        self.maps = DocumentMaps(docs)
        self.notes = notes  # teaching notes the reflector learned about this student
        self.reflector = reflector
        self.drawn: dict[str, set[str]] = {}  # doc_id → AI element ids drawn in earlier turns
        self.decisions = decisions
        self.budgets = budgets
        self.clock = clock

    # ------------------------------------------------------------------ turn

    async def run(self, ctx: TurnCtx) -> None:
        started = self.clock()
        stats = TurnStats()
        req = ctx.request if isinstance(ctx.request, EventContext) else None

        await self.history.load(ctx.doc_id)
        pages = await self._visible_pages(ctx.doc_id, req)
        figures_text = await self._figures_text(ctx.doc_id, [p.n for p in pages])
        gone = self._gone_marks(ctx.doc_id, req)
        notes = notes_for_context(await self.notes.get(ctx.doc_id)) if self.notes is not None else []
        if self.learner is not None:
            learner_text = await learner_context(self.learner, ctx.doc_id, notes)
        else:
            learner_text = ("Teaching notes:\n" + "\n".join(f"- {n}" for n in notes)) if notes else None
        doc_map = None
        if not self._map_given(ctx.doc_id):
            try:
                doc_map = await self.maps.get(ctx.doc_id)
            except Exception:  # the map helps; a turn never fails for it
                log.exception("could not build the document map of %s", ctx.doc_id)
        self.history.append(
            ctx.doc_id,
            {
                "role": "user",
                "content": user_turn_content(
                    req, pages, self._instruction(ctx), await self.docs.page_count(ctx.doc_id), gone, learner_text,
                    doc_map, figures_text,
                ),
            },
        )
        try:
            await self._loop(ctx, stats, started)
        finally:
            self.drawn.setdefault(ctx.doc_id, set()).update(ctx.state.get("created_ids", []))
            if stats.cost_usd is None:
                stats.cost_usd = estimate_cost(getattr(self.llm, "model", None), stats)
            log.info("turn %s %s stats=%s", ctx.turn_id[:8], ctx.cause, stats.__dict__)
            self.decisions.record(
                ctx.doc_id,
                trigger=ctx.cause,
                chosen="tutor_turn",
                rationale=(ctx.goal or ("student message" if ctx.cause == "chat" else ""))
                + (f"\nBu öğrenci hakkında öğrendiklerini kullandı: {', '.join(notes)}" if notes else ""),
                tools_called=stats.tools_called,
                latency_ms=int((self.clock() - started) * 1000),
                payload={"turn_id": ctx.turn_id, "model": getattr(self.llm, "model", None),
                         "teaching_notes_in_context": [n.split("]")[0].lstrip("[") for n in notes], **stats.__dict__},
            )
            if self.reflector is not None:
                self.reflector.schedule(ctx.doc_id)  # after the turn, off its critical path

    async def _loop(self, ctx: TurnCtx, stats: TurnStats, started: float) -> None:
        wrap_up = False  # tool budget used up: one last call with tools disabled
        while True:
            remaining = self.budgets.max_seconds - (self.clock() - started)
            if remaining <= 0:
                stats.budget_hit = "time"
                self._timed_out(ctx)
                return
            try:
                msg = await asyncio.wait_for(
                    self.llm.stream(
                        system=SYSTEM_PROMPT,
                        tools=self.tool_defs,
                        messages=self.history.messages(ctx.doc_id),
                        on_text=ctx.text,
                        tool_choice={"type": "none"} if wrap_up else None,
                    ),
                    timeout=remaining,
                )
            except TimeoutError:
                # Nothing was appended for this call, so history stays valid.
                stats.budget_hit = "time"
                self._timed_out(ctx)
                return
            except anthropic.APIConnectionError as e:
                log.warning("LLM unreachable: %s", e)
                raise TurnError("AI'ya şu an ulaşılamıyor (bağlantı sorunu). Lütfen biraz sonra tekrar dene.") from e
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
                log.error("LLM key rejected: %s", e)
                raise TurnError("AI şu an kullanılamıyor (anahtar sorunu).") from e
            except anthropic.RateLimitError as e:
                raise TurnError("AI şu an çok yoğun. Lütfen birkaç saniye sonra tekrar dene.") from e
            stats.add(msg)
            self.history.append(ctx.doc_id, {"role": "assistant", "content": [b.to_dict() for b in msg.content]})
            tool_uses = [b for b in msg.content if b.type == "tool_use"]

            if msg.stop_reason == "refusal":
                self._close(ctx, tool_uses, "The turn ended before this tool ran.")
                ctx.text("Bu isteğe yardımcı olamıyorum.")
                return
            if not tool_uses:
                return
            if wrap_up:
                self._close(ctx, tool_uses, "Tool budget for this turn is used up.")
                return

            results = []
            for tu in tool_uses:
                if msg.stop_reason == "max_tokens":
                    results.append(_error_result(tu.id, "Tool input was cut off (max_tokens). Call again."))
                elif len(stats.tools_called) >= self.budgets.max_tool_calls:
                    stats.budget_hit = "tool_calls"
                    wrap_up = True
                    results.append(_error_result(tu.id, "Tool budget for this turn is used up. Answer with what you have."))
                else:
                    results.append(await self._run_tool(tu.id, tu.name, tu.input, ctx, stats))
            self.history.append(ctx.doc_id, {"role": "user", "content": results})

    def _close(self, ctx: TurnCtx, tool_uses: list, reason: str) -> None:
        if tool_uses:
            self.history.append(
                ctx.doc_id, {"role": "user", "content": [_error_result(tu.id, reason) for tu in tool_uses]}
            )

    # ------------------------------------------------------------------ tools

    async def _run_tool(self, tool_use_id: str, name: str, raw: Any, ctx: TurnCtx, stats: TurnStats) -> dict:
        stats.tools_called.append(name)
        tool = self.tools.get(name)
        if tool is None:
            stats.tool_errors += 1
            return _error_result(tool_use_id, f"Unknown tool {name!r}.")
        try:
            args = tool.input_model.model_validate(raw)
        except ValidationError as e:
            stats.tool_errors += 1
            problems = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
            log.info("tool %s invalid input: %s", name, problems)
            return _error_result(tool_use_id, f"Invalid input: {problems}")

        ctx.tool_status(name, "started", getattr(tool, "status_label", name))
        try:
            result = await tool.run(args, ctx)
        except ToolError as e:
            log.info("tool %s refused: %s", name, e)
            stats.tool_errors += 1
            ctx.tool_status(name, "error", "Bu adım yapılamadı, yeniden deneniyor")
            return _error_result(tool_use_id, str(e))
        except Exception:
            log.exception("tool %s crashed", name)
            stats.tool_errors += 1
            ctx.tool_status(name, "error", "Bu adım yapılamadı")
            return _error_result(tool_use_id, "The tool failed with an internal error.")

        for command in result.ui_commands:
            ctx.ui(command)
        ctx.tool_status(name, "done", result.label or name)
        return {"type": "tool_result", "tool_use_id": tool_use_id, "content": result.model_text}

    # ------------------------------------------------------------------ context

    def _gone_marks(self, doc_id: str, req: EventContext | None) -> list[str]:
        """AI marks drawn in earlier turns that the board no longer has (the board is the truth).

        History may still say "highlighted p.1" after a reload or in another browser; telling the model
        explicitly keeps it from claiming a mark that is not there. Reported once, then forgotten.
        """
        drawn = self.drawn.get(doc_id)
        if not drawn or req is None:
            return []
        on_board = {e.id for e in req.elements_summary}
        gone = sorted(drawn - on_board)
        drawn.difference_update(gone)
        return gone

    @staticmethod
    def _timed_out(ctx: TurnCtx) -> None:
        """A turn that ran out of time before saying anything still tells the student what happened."""
        if not ctx.state.get("text_sent"):
            ctx.text("Bu yanıt zaman sınırına takıldı (yapay zekâ servisi yavaş cevap verdi). "
                     "Sorunu tekrar gönderir misin?")

    def _map_given(self, doc_id: str) -> bool:
        """The map goes into the conversation once; history (also after a restart) shows whether it did."""
        for m in self.history.messages(doc_id):
            if m["role"] == "user" and isinstance(m["content"], list):
                if any(b.get("type") == "text" and "<document_map" in b.get("text", "") for b in m["content"]):
                    return True
        return False

    async def _figures_text(self, doc_id: str, page_numbers: list[int]) -> str | None:
        """Pictures and charts on the pages in view, by id, so the model can point at them."""
        index = getattr(self.docs, "figures", None)
        if index is None:
            return None
        try:
            lines = [f"p.{n}: " + "; ".join(f.describe() for f in figs)
                     for n in page_numbers if (figs := await index.on_page(doc_id, n))]
        except Exception:  # figures help; a turn never fails for them
            log.exception("could not list the figures of %s", doc_id)
            return None
        return "\n".join(lines) or None

    async def _visible_pages(self, doc_id: str, req: EventContext | None) -> list[PageText]:
        if req is None:
            return []
        pages = []
        for n in req.visible_pages[:MAX_CONTEXT_PAGES]:
            page = await self.docs.page_text(doc_id, n)
            if page is not None:
                pages.append(page)
        return pages

    @staticmethod
    def _instruction(ctx: TurnCtx) -> str:
        if isinstance(ctx.request, ChatRequest):
            return f"Student's message:\n{ctx.request.message}"
        if ctx.goal and ctx.cause == "quiz":
            if ctx.free_area is not None:  # the card is on the canvas; notes go beside it
                return (
                    f"The student submitted the quiz. Your goal for this turn: {ctx.goal}\n"
                    "Your chat reply appears at the bottom of the quiz card: keep it to one short sentence. "
                    "The hints go on the board beside the card (write_text), and point at the source on the page."
                )
            return (
                f"The student submitted the quiz. Your goal for this turn: {ctx.goal}\n"
                "Your reply appears with the quiz card (not in a chat box): write the feedback there and "
                "point at the source on the board."
            )
        if ctx.goal:
            return (
                f"The student did not write anything. Your goal for this turn: {ctx.goal}\n"
                "There is no chat box in this turn: put what the student should read on the board."
            )
        return "The student did not write anything. Decide whether a short, helpful step is useful."
