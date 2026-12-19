from fastapi import APIRouter

from app.agent.llm import llm_configured
from app.config import settings

router = APIRouter()


@router.get("/health")
async def health() -> dict:
    """Liveness plus the agent settings QA needs to check a deploy (no secrets)."""
    provider = "anthropic" if settings.anthropic_api_key else "openrouter" if settings.openrouter_api_key else None
    return {
        "ok": True,
        "agent": {
            "llm": provider if llm_configured() else ("mock" if settings.mock_tutor else "unavailable"),
            "model": settings.model if llm_configured() else None,
            "jev": settings.jev_model if settings.jev_enabled and settings.openrouter_api_key else "rules only",
            "proactive_dwell_s": settings.proactive_dwell_s,
        },
    }
