"""Owner: B. The one place that talks to the model API.

ANTHROPIC_API_KEY set → Anthropic directly. Otherwise OPENROUTER_API_KEY → the same Messages
API through OpenRouter (it speaks the Anthropic format, so no adapter is needed).

The Tutor depends on the narrow `LLM` protocol, so tests can script responses without a key.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from anthropic import AsyncAnthropic
from anthropic.types import Message

from app.config import settings


class LLM(Protocol):
    async def stream(
        self,
        *,
        system: str,
        tools: list[dict],
        messages: list[dict],
        on_text: Callable[[str], None],
        tool_choice: dict | None = None,
    ) -> Message: ...


def llm_configured() -> bool:
    return bool(settings.anthropic_api_key or settings.openrouter_api_key)


def make_client() -> AsyncAnthropic:
    if settings.anthropic_api_key:
        return AsyncAnthropic(api_key=settings.anthropic_api_key)
    if settings.openrouter_api_key:
        return AsyncAnthropic(
            base_url=settings.openrouter_base_url, auth_token=settings.openrouter_api_key, api_key=None
        )
    raise RuntimeError("Set ANTHROPIC_API_KEY or OPENROUTER_API_KEY")


class AnthropicLLM:
    def __init__(self, client: AsyncAnthropic | None = None, model: str | None = None) -> None:
        self._client = client
        self.model = model or settings.model

    @property
    def client(self) -> AsyncAnthropic:
        if self._client is None:
            self._client = make_client()
        return self._client

    async def complete(self, *, system: str, messages: list[dict], max_tokens: int = 4000) -> Message:
        """One non-streaming call without tools (vision transcription, hints for the eval)."""
        return await self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            output_config={"effort": settings.effort},
        )

    async def stream(self, *, system, tools, messages, on_text, tool_choice=None) -> Message:
        params: dict[str, Any] = dict(
            model=self.model,
            max_tokens=16000,
            system=system,
            tools=tools,
            messages=messages,
            # Auto-caches the last cacheable block: history is append-only, so every
            # next request in the turn reads the previous prefix from cache.
            cache_control={"type": "ephemeral"},
            output_config={"effort": settings.effort},
        )
        if tool_choice:
            params["tool_choice"] = tool_choice
        async with self.client.messages.stream(**params) as stream:
            async for event in stream:
                if event.type == "text":
                    on_text(event.text)
            return await stream.get_final_message()
