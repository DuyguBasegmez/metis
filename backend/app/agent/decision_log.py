"""Owner: B. Decision log (SCOPE-v2.md 2.2): every Tutor turn and trigger decision.

The wire entry (`DecisionLogEntry`) feeds the "Why did Metis do this?" panel. `payload` holds
the extra internal data (token usage, cost, stop reasons, budget hits) for the eval and is not
sent to the client. In memory for now; the `decision_log` table comes with Postgres.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from app.agent.hub import StreamHub
from app.agent.turns import now_iso
from app.contracts.models import DecisionEvent, DecisionLogEntry


@dataclass
class DecisionRecord:
    doc_id: str
    entry: DecisionLogEntry
    payload: dict = field(default_factory=dict)


class DecisionLog:
    def __init__(self, hub: StreamHub) -> None:
        self.hub = hub
        self._records: dict[str, list[DecisionRecord]] = defaultdict(list)

    def record(self, doc_id: str, *, trigger: str, chosen: str, payload: dict | None = None, **fields) -> DecisionLogEntry:
        entry = DecisionLogEntry(id=str(uuid.uuid4()), ts=now_iso(), trigger=trigger, chosen=chosen, **fields)
        self._records[doc_id].append(DecisionRecord(doc_id, entry, payload or {}))
        self.hub.publish(doc_id, DecisionEvent(entry=entry))
        return entry

    async def load(self, doc_id: str) -> None:
        """No-op here; `PgDecisionLog` reads the document's entries back after a restart."""

    def entries(self, doc_id: str) -> list[DecisionLogEntry]:
        return [r.entry for r in self._records[doc_id]]

    def records(self, doc_id: str) -> list[DecisionRecord]:
        return list(self._records[doc_id])
