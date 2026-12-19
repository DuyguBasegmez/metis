"""Owner: B. Process-wide singletons wired together.

LLM key configured → the real Tutor. No key → UnavailableTutor (a clear error, never canned AI
text), or MockTutor when MOCK_TUTOR=1 for frontend development.
"""

from app.agent.checks import CheckRegistry, PgCheckRegistry
from app.agent.decision_log import DecisionLog
from app.agent.history import ConversationStore
from app.agent.pg_stores import PgConversationStore, PgDecisionLog
from app.agent.hub import hub
from app.agent.invariants import CommandValidator, ElementBudget, VerifiedMistakesOnly, guarded
from app.agent.llm import AnthropicLLM, llm_configured
from app.agent.mock_tutor import MockTutor
from app.agent.tutor import Tutor
from app.agent.trigger import TriggerGate
from app.agent.turns import TurnManager
from app.agent.unavailable import UnavailableTutor
from app.config import settings
from app.tools.base import Tool
from app.agent.vision import Vision
from app.tools.canvas import Annotate, Erase, Highlight, PanTo, WriteText
from app.tools.check import CheckHandwrittenWork, HandwritingBlocks, RecheckWork
from app.verifier import verify_steps
from app.tools.doc_source import DbDocumentSource, DocumentSource
from app.tools.learn import MakeQuiz, RecordHypotheses, ResolveHypotheses, StudyOverview
from app.tools.read import GetPageText, SearchDocument
from app.agent.learning import Learner, default_learner
from app.agent.quizzes import PgQuizStore, QuizStore
from app.agent.reflection import PgNoteStore, Reflector, reflect_model


def build_tools(docs: DocumentSource, checks: CheckRegistry, blocks: HandwritingBlocks | None = None,
                vision: Vision | None = None, learner: Learner | None = None,
                quizzes: QuizStore | None = None) -> list[Tool]:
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
        CheckHandwrittenWork(checks, blocks or HandwritingBlocks(), (vision or Vision()).transcribe, verify_steps,
                             learner),
        RecheckWork(checks, verify_steps),
    ] + ([] if learner is None else [
        MakeQuiz(quizzes or QuizStore(), learner, docs, verify_steps),
        RecordHypotheses(learner),
        ResolveHypotheses(learner),
        StudyOverview(learner),
    ])


docs = DbDocumentSource()
checks = PgCheckRegistry()
blocks = HandwritingBlocks()
history = PgConversationStore()
decisions = PgDecisionLog(hub)
learner = default_learner()
quizzes = PgQuizStore()
vision_llm = AnthropicLLM()  # side calls (vision, grading): never the Tutor's history

notes = PgNoteStore()
if llm_configured():
    reflector = Reflector(AnthropicLLM(model=reflect_model()), history, notes, decisions)
    tutor = Tutor(AnthropicLLM(), tools=build_tools(docs, checks, blocks, learner=learner, quizzes=quizzes),
                  docs=docs, history=history, decisions=decisions, learner=learner, notes=notes,
                  reflector=reflector)
elif settings.mock_tutor:
    tutor = MockTutor()
else:
    tutor = UnavailableTutor()
turns = TurnManager(hub, tutor, decisions)
gate = TriggerGate(turns, decisions, docs, learner=learner)
