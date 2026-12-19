"""Owner: B. Process-wide singletons wired together.

With an LLM key configured the real Tutor runs; without one, MockTutor replays the 4.5 example
so the frontend can still be developed against a live stream.
"""

from app.agent.decision_log import DecisionLog
from app.agent.history import ConversationStore
from app.agent.hub import hub
from app.agent.llm import AnthropicLLM, llm_configured
from app.agent.mock_tutor import MockTutor
from app.agent.tutor import Tutor
from app.agent.turns import TurnManager
from app.tools.doc_source import StubDocumentSource
from app.tools.read import GetPageText

docs = StubDocumentSource()  # → DB-backed source once C's pages table lands
history = ConversationStore()
decisions = DecisionLog(hub)

tutor = (
    Tutor(AnthropicLLM(), tools=[GetPageText(docs)], docs=docs, history=history, decisions=decisions)
    if llm_configured()
    else MockTutor()
)
turns = TurnManager(hub, tutor, decisions)
