"""Owner: B. Results of check-my-work runs, kept so the I1 guard can look them up.

A check numbers the handwritten lines 1..n top to bottom (SCOPE-v2.md 4.8) and stores, per
line, the Verifier status of the step *into* that line, i.e. `line_status[t.i] = t.status` for
every Verifier transition t. Line 1 has a status only when the problem text was verified too.
The check-my-work tool writes records; annotate's I1 guard only reads them.

`CheckRegistry` keeps them in memory (tests). `PgCheckRegistry` (the app) also writes them to the
`checks` table, so a red mark on an old check still works after a restart or redeploy.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.contracts.models import Rect
from app.db import Base, SessionLocal

log = logging.getLogger(__name__)

LineStatus = Literal["equivalent", "implication_only", "not_equivalent", "unparsed"]


@dataclass
class CheckRecord:
    check_id: str
    doc_id: str
    page: int | None
    line_rects: list[Rect]  # index 0 = line 1
    transcription: list[str]
    line_status: dict[int, LineStatus] = field(default_factory=dict)  # 1-based line → status
    problem: str | None = None  # when given, line_status[1] is problem → line 1

    def rect(self, line_idx: int) -> Rect | None:
        return self.line_rects[line_idx - 1] if 1 <= line_idx <= len(self.line_rects) else None


class CheckRegistry:
    """In memory only. Methods are async so `PgCheckRegistry` can stand in for it."""

    def __init__(self) -> None:
        self._checks: dict[str, CheckRecord] = {}

    async def add(self, doc_id: str, page: int | None, line_rects: list[Rect], transcription: list[str],
            line_status: dict[int, LineStatus], problem: str | None = None) -> CheckRecord:
        rec = CheckRecord(f"chk-{uuid.uuid4().hex[:8]}", doc_id, page, line_rects, transcription, line_status,
                          problem)
        self._checks[rec.check_id] = rec
        return rec

    async def get(self, doc_id: str, check_id: str) -> CheckRecord | None:
        rec = self._checks.get(check_id)
        return rec if rec is not None and rec.doc_id == doc_id else None


class CheckRow(Base):
    """SCOPE-v2.md 4.9 `checks`. document_id is a plain string (no FK) like the in-memory record."""

    __tablename__ = "checks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(64), index=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_rects: Mapped[list] = mapped_column(JSONB)  # [{x, y, width, height}], index 0 = line 1
    transcription: Mapped[list] = mapped_column(JSONB)  # [str]
    line_status: Mapped[dict] = mapped_column(JSONB)  # {"2": "equivalent", ...} (JSON keys are strings)
    problem: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


def _to_row(rec: CheckRecord) -> CheckRow:
    return CheckRow(
        id=rec.check_id, document_id=rec.doc_id, page=rec.page,
        line_rects=[r.model_dump() for r in rec.line_rects], transcription=list(rec.transcription),
        line_status={str(k): v for k, v in rec.line_status.items()}, problem=rec.problem,
    )


def _from_row(row: CheckRow) -> CheckRecord:
    return CheckRecord(
        check_id=row.id, doc_id=row.document_id, page=row.page,
        line_rects=[Rect(**r) for r in row.line_rects], transcription=list(row.transcription),
        line_status={int(k): v for k, v in (row.line_status or {}).items()}, problem=row.problem,
    )


class PgCheckRegistry(CheckRegistry):
    """Memory cache in front of the `checks` table.

    A failed DB write is logged, not raised: the check still works for this process, it just won't
    survive a restart. A failed read means "unknown check", which I1 already treats safely (no red mark).
    """

    async def add(self, doc_id: str, page: int | None, line_rects: list[Rect], transcription: list[str],
                  line_status: dict[int, LineStatus], problem: str | None = None) -> CheckRecord:
        rec = await super().add(doc_id, page, line_rects, transcription, line_status, problem)
        try:
            async with SessionLocal() as s:
                s.add(_to_row(rec))
                await s.commit()
        except Exception:
            log.exception("could not store check %s", rec.check_id)
        return rec

    async def get(self, doc_id: str, check_id: str) -> CheckRecord | None:
        rec = await super().get(doc_id, check_id)
        if rec is not None or check_id in self._checks:
            return rec
        try:
            async with SessionLocal() as s:
                row = await s.get(CheckRow, check_id)
        except Exception:
            log.exception("could not load check %s", check_id)
            return None
        if row is None:
            return None
        rec = _from_row(row)
        self._checks[rec.check_id] = rec
        return rec if rec.doc_id == doc_id else None
