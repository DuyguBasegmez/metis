"""Owner: B. The Tutor used when no LLM key is configured.

It never answers with canned AI text (the rules count that against us); the student sees a clear
error instead. Filling ANTHROPIC_API_KEY or OPENROUTER_API_KEY and restarting is enough.
"""

from app.agent.turns import TurnCtx, TurnError

UNAVAILABLE = "AI şu an kullanılamıyor. Lütfen biraz sonra tekrar dene."


class UnavailableTutor:
    async def run(self, ctx: TurnCtx) -> None:
        raise TurnError(UNAVAILABLE)
