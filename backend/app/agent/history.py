"""Owner: B. Conversation history per document. Append-only (SCOPE-v2.md 4.0 "Image history").

Opus 5.5 checks that earlier turns are byte-identical, so there is deliberately no way to
edit or delete a message here. In memory for now; the `messages` table comes with Postgres.
"""

from __future__ import annotations

import copy
from collections import defaultdict


class ConversationStore:
    def __init__(self) -> None:
        self._messages: dict[str, list[dict]] = defaultdict(list)

    async def load(self, doc_id: str) -> None:
        """No-op here; `PgConversationStore` reads the document's history back after a restart."""

    def messages(self, doc_id: str) -> list[dict]:
        """A deep copy: callers may extend it for a request but cannot mutate stored history."""
        return copy.deepcopy(self._messages[doc_id])

    def append(self, doc_id: str, message: dict) -> None:
        if message.get("role") not in ("user", "assistant"):
            raise ValueError("role must be user or assistant")
        self._messages[doc_id].append(copy.deepcopy(message))
