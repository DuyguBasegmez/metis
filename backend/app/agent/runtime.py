"""Owner: B. Process-wide singletons wired together. Swap MockTutor for the real Tutor here."""

from app.agent.hub import hub
from app.agent.mock_tutor import MockTutor
from app.agent.turns import TurnManager

turns = TurnManager(hub, MockTutor())
