"""Owner: B. Hooks for C's eval runner (backend/eval/hooks.py documents the signatures).

They call the same code the product uses: the check-my-work transcription, the vision-only
ablation baseline and the Tutor's hint for a verified mistake.
"""

from __future__ import annotations

from app.agent.llm import AnthropicLLM
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.vision import Vision

_vision: Vision | None = None


def _v() -> Vision:
    global _vision
    if _vision is None:
        _vision = Vision()
    return _vision


async def transcribe_lines(image_png: bytes, n_lines: int | None) -> list[str]:
    return await _v().transcribe(image_png, n_lines)


async def vision_only_first_error(image_png: bytes, n_lines: int | None) -> int | None:
    return await _v().first_error_vision_only(image_png, n_lines)


HINT_TASK = """\
The student asked you to check this handwritten solution. A symbolic checker verified each step:
{rows}

Write your reply to the student: the first rung of the hint ladder for the first wrong line. Point \
to where the problem is and which idea to look at again. Do not give the corrected line or the \
final answer. Two or three sentences, in Turkish."""


async def generate_hint(sample: dict, verify_result: dict) -> str:
    status = {t["i"]: t["status"] for t in verify_result.get("transitions", [])}
    rows = "\n".join(
        f"{i}. {line}  → {status.get(i, 'starting line')}" for i, line in enumerate(sample["lines"], start=1)
    )
    msg = await AnthropicLLM().complete(
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": HINT_TASK.format(rows=rows)}],
        max_tokens=2000,
    )
    return "".join(b.text for b in msg.content if b.type == "text").strip()
