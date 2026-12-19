"""Owner: C. Tables topics, mastery, evidence, hypotheses (SCOPE-v2.md 4.9)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.ingest.tables import utcnow


def _uuid() -> str:
    return str(uuid.uuid4())


class TopicRow(Base):
    __tablename__ = "topics"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    # lower(trim(name)), so "Eigenvalues" and "eigenvalues " are the same topic
    key: Mapped[str] = mapped_column(String(200))
    page_refs: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)

    __table_args__ = (UniqueConstraint("document_id", "key", name="uq_topics_doc_key"),)


class MasteryRow(Base):
    __tablename__ = "mastery"

    topic_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True
    )
    p_mastery: Mapped[float] = mapped_column(Float)
    n_obs: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EvidenceRow(Base):
    __tablename__ = "evidence"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=_uuid)
    topic_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("topics.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))  # quiz | check | diagnostic
    ref_id: Mapped[str] = mapped_column(String(100))
    correct: Mapped[bool] = mapped_column(Boolean)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class HypothesisRow(Base):
    __tablename__ = "hypotheses"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=_uuid)
    topic_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("topics.id", ondelete="CASCADE"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    prob: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | confirmed | rejected
    evidence_ids: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
