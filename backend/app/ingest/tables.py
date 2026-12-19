"""Owner: C. Tables documents, pages, scenes (SCOPE-v2.md 4.9)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Computed, DateTime, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.auth import tables as _auth_tables  # noqa: F401  # users must be known for the FK
from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocumentRow(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))
    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(300))
    page_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # NULL only for documents uploaded before accounts existed: nobody can open those.
    owner_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # What the upload guard found and did (app/ingest/guard.py GuardReport): counts and kinds, no content.
    guard: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class PageRow(Base):
    __tablename__ = "pages"

    document_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    n: Mapped[int] = mapped_column(Integer, primary_key=True)  # 1-based
    width: Mapped[float] = mapped_column(Float)
    height: Mapped[float] = mapped_column(Float)
    canvas_x: Mapped[float] = mapped_column(Float)
    canvas_y: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text, default="")
    # [[x0, y0, x1, y1, "word", block, line, word_no], ...] in PAGE coordinates (points, top-left origin)
    words: Mapped[list] = mapped_column(JSONB, default=list)
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('simple', coalesce(text, ''))", persisted=True))

    __table_args__ = (Index("ix_pages_tsv", "tsv", postgresql_using="gin"),)


class SceneRow(Base):
    __tablename__ = "scenes"

    document_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    elements: Mapped[list] = mapped_column(JSONB, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
