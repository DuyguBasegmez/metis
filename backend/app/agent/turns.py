"""Owner: B. Turn lifecycle: one turn at a time per document (SCOPE-v2.md 4.0 "Turn lock").

- `start(...)` (chat, offer_accepted) always runs: if a turn is busy it waits for the lock.
- `try_start_proactive(...)` is dropped when the document is busy and logged as a
  `decision` with `chosen: "dropped_busy"`.

The Tutor only sees `TurnCtx`; it never touches the hub or the lock directly.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol

from pydantic import BaseModel

from app.agent.hub import StreamHub
from app.contracts.models import (
    DecisionEvent,
    DecisionLogEntry,
    DoneEvent,
    ErrorEvent,
    Point,
    Rect,
    TextDeltaEvent,
    ToolStatusEvent,
    TurnStartEvent,
    UICommand,
    UIEvent,
)

log = logging.getLogger(__name__)

Cause = Literal["chat", "proactive", "offer", "quiz"]


class TurnError(Exception):
    """A failure whose message is safe and useful to show the student (Turkish)."""


GENERIC_ERROR = "Metis bu adımda bir hatayla karşılaştı. Lütfen tekrar dene."


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class TurnCtx:
    """Everything a Tutor turn needs. `request` is the ChatRequest / MetisEvent that caused it."""

    turn_id: str
    doc_id: str
    cause: Cause
    goal: str | None
    request: BaseModel | None
    hub: StreamHub = field(repr=False)
    # Where this turn's board content belongs when there is no ask box: the accepted offer's spot,
    # or beside the handwriting that triggered a proactive turn. write_text places text there.
    anchor: Point | None = None
    # A spot off the pages where this turn may write: the column beside a graded quiz card.
    free_area: Rect | None = None
    # Per-turn scratch space for tools and invariants (element budget, placed rects, created ids).
    state: dict = field(default_factory=dict)

    def text(self, text: str) -> None:
        if text.strip():
            self.state["text_sent"] = True
        self.hub.publish(self.doc_id, TextDeltaEvent(turn_id=self.turn_id, text=text))

    def tool_status(self, tool: str, status: Literal["started", "done", "error"], label: str) -> None:
        self.hub.publish(
            self.doc_id, ToolStatusEvent(turn_id=self.turn_id, tool=tool, status=status, label=label)
        )

    def ui(self, command: UICommand | dict) -> None:
        cmd = command if isinstance(command, UICommand) else UICommand.model_validate(command)
        self.hub.publish(self.doc_id, UIEvent(turn_id=self.turn_id, command=cmd))


class Tutor(Protocol):
    async def run(self, ctx: TurnCtx) -> None: ...


class TurnManager:
    def __init__(self, hub: StreamHub, tutor: Tutor, decisions=None) -> None:
        self.hub = hub
        self.tutor = tutor
        self.decisions = decisions  # app.agent.decision_log.DecisionLog; None → publish only
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task] = set()  # keep references so tasks aren't GC'd mid-turn

    def _lock(self, doc_id: str) -> asyncio.Lock:
        return self._locks.setdefault(doc_id, asyncio.Lock())

    def is_busy(self, doc_id: str) -> bool:
        return self._lock(doc_id).locked()

    def start(
        self, doc_id: str, cause: Cause, request: BaseModel | None = None, goal: str | None = None,
        anchor: Point | None = None, free_area: Rect | None = None,
    ) -> str:
        """Schedule a turn; queues behind a running turn. Returns the turn_id immediately."""
        ctx = TurnCtx(
            turn_id=str(uuid.uuid4()), doc_id=doc_id, cause=cause, goal=goal, request=request, hub=self.hub,
            anchor=anchor, free_area=free_area,
        )
        task = asyncio.create_task(self._run(ctx), name=f"turn-{ctx.turn_id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return ctx.turn_id

    def try_start_proactive(
        self, doc_id: str, request: BaseModel | None = None, goal: str | None = None, trigger: str = "proactive",
        anchor: Point | None = None,
    ) -> str | None:
        """Start a proactive turn only if the document is idle; otherwise log `dropped_busy`."""
        if self.is_busy(doc_id):
            if self.decisions is not None:
                self.decisions.record(
                    doc_id, trigger=trigger, chosen="dropped_busy",
                    rationale="A turn is already running for this document.",
                )
                return None
            self.hub.publish(
                doc_id,
                DecisionEvent(
                    entry=DecisionLogEntry(
                        id=str(uuid.uuid4()),
                        ts=now_iso(),
                        trigger=trigger,
                        chosen="dropped_busy",
                        rationale="A turn is already running for this document.",
                    )
                ),
            )
            return None
        return self.start(doc_id, "proactive", request=request, goal=goal, anchor=anchor)

    async def _run(self, ctx: TurnCtx) -> None:
        async with self._lock(ctx.doc_id):
            self.hub.publish(ctx.doc_id, TurnStartEvent(turn_id=ctx.turn_id, cause=ctx.cause, goal=ctx.goal))
            try:
                await self.tutor.run(ctx)
            except TurnError as e:
                log.warning("turn %s: %s", ctx.turn_id, e)
                self.hub.publish(ctx.doc_id, ErrorEvent(turn_id=ctx.turn_id, message=str(e)))
                return
            except Exception:
                log.exception("turn %s failed", ctx.turn_id)
                self.hub.publish(ctx.doc_id, ErrorEvent(turn_id=ctx.turn_id, message=GENERIC_ERROR))
                return
            self.hub.publish(ctx.doc_id, DoneEvent(turn_id=ctx.turn_id))

    async def drain(self) -> None:
        """Wait for all scheduled turns (tests, shutdown)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
