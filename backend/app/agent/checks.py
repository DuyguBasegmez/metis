"""Owner: B. Results of check-my-work runs, kept so the I1 guard can look them up.

A check numbers the handwritten lines 1..n top to bottom (SCOPE-v2.md 4.8) and stores, per
line, the Verifier status of the step *into* that line, i.e. `line_status[t.i] = t.status` for
every Verifier transition t. Line 1 has a status only when the problem text was verified too.
The check-my-work tool writes records; annotate's I1 guard only reads them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Literal

from app.contracts.models import Rect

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
    def __init__(self) -> None:
        self._checks: dict[str, CheckRecord] = {}

    def add(self, doc_id: str, page: int | None, line_rects: list[Rect], transcription: list[str],
            line_status: dict[int, LineStatus], problem: str | None = None) -> CheckRecord:
        rec = CheckRecord(f"chk-{uuid.uuid4().hex[:8]}", doc_id, page, line_rects, transcription, line_status,
                          problem)
        self._checks[rec.check_id] = rec
        return rec

    def get(self, doc_id: str, check_id: str) -> CheckRecord | None:
        rec = self._checks.get(check_id)
        return rec if rec is not None and rec.doc_id == doc_id else None
