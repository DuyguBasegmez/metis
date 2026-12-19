"""Postgres-backed conversation history and decision log (SCOPE-v2.md 4.9 `messages`, `decision_log`).

Written by C at the team's request; the in-memory classes (B) stay the source of behaviour and
are what the tests use. These subclasses keep the same sync API and add:
- write-through: every append/record is also inserted in the background (a failed insert is logged;
  the turn goes on and only that row would be missing after a restart);
- `await load(doc_id)`: on first use of a document after a restart, read its rows back.

`messages.content` is `json`, not `jsonb`: jsonb reorders object keys, and history must come back
byte-identical (Opus 5.5 checks earlier turns; it also keeps the prompt cache warm).
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, select
from sqlalchemy.dialects.postgresql import JSON, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.agent.decision_log import DecisionLog, DecisionRecord
from app.agent.history import ConversationStore
from app.contracts.models import DecisionLogEntry
from app.db import Base, SessionLocal

log = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MessageRow(Base):
    __tablename__ = "messages"

    document_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)  # 0-based position in the history
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[object] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class DecisionRow(Base):
    __tablename__ = "decision_log"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ts: Mapped[str] = mapped_column(String(40), index=True)  # ISO 8601 UTC, sorts as text
    document_id: Mapped[str] = mapped_column(String(64), index=True)
    trigger: Mapped[str] = mapped_column(String(64))
    entry: Mapped[dict] = mapped_column(JSONB)  # DecisionLogEntry (what the panel shows)
    payload: Mapped[dict] = mapped_column(JSONB)  # internal stats for the eval


class _Background:
    """Fire-and-forget inserts that are kept referenced until done and never raise."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()

    def insert(self, row: Base, what: str) -> None:
        async def go() -> None:
            try:
                async with SessionLocal() as s:
                    s.add(row)
                    await s.commit()
            except Exception:
                log.exception("could not store %s", what)

        try:
            task = asyncio.get_running_loop().create_task(go())
        except RuntimeError:  # no loop (sync caller outside the app): keep it in memory only
            return
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


def _plain(value: object) -> object:
    return json.loads(json.dumps(value, default=str))


class PgConversationStore(ConversationStore):
    def __init__(self) -> None:
        super().__init__()
        self._loaded: set[str] = set()
        self._lock = asyncio.Lock()
        self._bg = _Background()

    async def load(self, doc_id: str) -> None:
        if doc_id in self._loaded:
            return
        async with self._lock:
            if doc_id in self._loaded:
                return
            try:
                async with SessionLocal() as s:
                    rows = (await s.scalars(
                        select(MessageRow).where(MessageRow.document_id == doc_id).order_by(MessageRow.seq)
                    )).all()
            except Exception:
                log.exception("could not load history of %s", doc_id)
                return  # try again next turn
            if not self._messages[doc_id]:  # nothing appended meanwhile
                self._messages[doc_id] = [{"role": r.role, "content": r.content} for r in rows]
            self._loaded.add(doc_id)

    def append(self, doc_id: str, message: dict) -> None:
        super().append(doc_id, message)
        seq = len(self._messages[doc_id]) - 1
        self._bg.insert(
            MessageRow(document_id=doc_id, seq=seq, role=message["role"], content=_plain(message["content"])),
            f"message {doc_id}#{seq}",
        )


class PgDecisionLog(DecisionLog):
    def __init__(self, hub) -> None:
        super().__init__(hub)
        self._loaded: set[str] = set()
        self._lock = asyncio.Lock()
        self._bg = _Background()

    async def load(self, doc_id: str) -> None:
        if doc_id in self._loaded:
            return
        async with self._lock:
            if doc_id in self._loaded:
                return
            try:
                async with SessionLocal() as s:
                    rows = (await s.scalars(
                        select(DecisionRow).where(DecisionRow.document_id == doc_id).order_by(DecisionRow.ts)
                    )).all()
            except Exception:
                log.exception("could not load decisions of %s", doc_id)
                return
            seen = {r.entry.id for r in self._records[doc_id]}
            older = [DecisionRecord(doc_id, DecisionLogEntry(**r.entry), r.payload or {})
                     for r in rows if r.id not in seen]
            self._records[doc_id] = older + self._records[doc_id]  # recorded before load = newer
            self._loaded.add(doc_id)

    def record(self, doc_id: str, *, trigger: str, chosen: str, payload: dict | None = None, **fields) -> DecisionLogEntry:
        entry = super().record(doc_id, trigger=trigger, chosen=chosen, payload=payload, **fields)
        self._bg.insert(
            DecisionRow(id=entry.id, ts=entry.ts, document_id=doc_id, trigger=trigger,
                        entry=entry.model_dump(), payload=_plain(payload or {})),
            f"decision {entry.id}",
        )
        return entry
