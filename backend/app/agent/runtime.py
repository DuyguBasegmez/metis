"""Owner: B. Process-wide singletons wired together.

With an LLM key configured the real Tutor runs; without one, MockTutor replays the 4.5 example
so the frontend can still be developed against a live stream.
"""

from app.agent.checks import CheckRegistry
from app.agent.decision_log import DecisionLog
from app.agent.history import ConversationStore
from app.agent.hub import hub
from app.agent.invariants import CommandValidator, ElementBudget, VerifiedMistakesOnly, guarded
from app.agent.llm import AnthropicLLM, llm_configured
from app.agent.mock_tutor import MockTutor
from app.agent.tutor import Tutor
from app.agent.turns import TurnManager
from app.tools.base import Tool
from app.tools.canvas import Annotate, Erase, Highlight, PanTo, WriteText
from app.ingest.doc_source import PgDocumentSource
from app.tools.doc_source import DocumentSource
from app.tools.read import GetPageText, SearchDocument


def build_tools(docs: DocumentSource, checks: CheckRegistry) -> list[Tool]:
    """Tool order is fixed: it is part of the cached prompt prefix."""
    canvas = [CommandValidator(docs), ElementBudget(limit=25)]  # validator first, budget counts only valid output
    return [
        GetPageText(docs),
        SearchDocument(docs),
        guarded(PanTo(docs), *canvas),
        guarded(Highlight(docs), *canvas),
        guarded(Annotate(docs, checks), VerifiedMistakesOnly(checks), *canvas),
        guarded(WriteText(docs), *canvas),
        guarded(Erase(), *canvas),
    ]


docs: DocumentSource = PgDocumentSource()  # pages table (C); StubDocumentSource stays for tests
checks = CheckRegistry()
history = ConversationStore()
decisions = DecisionLog(hub)

tutor = (
    Tutor(AnthropicLLM(), tools=build_tools(docs, checks), docs=docs, history=history, decisions=decisions)
    if llm_configured()
    else MockTutor()
)
turns = TurnManager(hub, tutor, decisions)
