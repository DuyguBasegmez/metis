"""Owner: B. Hooks for C's eval runner (backend/eval/hooks.py documents the signatures).

They call the same code the product uses: the check-my-work transcription, the vision-only
ablation baseline and the Tutor's hint for a verified mistake.
"""

from __future__ import annotations

import json
import re
import time

from app.agent.llm import AnthropicLLM
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.vision import Vision

_vision: Vision | None = None
_decide = None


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


async def trigger_decision(state: dict) -> dict:
    """The trigger gate's decision on one scenario state: the same function the live gate runs."""
    global _decide
    from app.agent.trigger import default_decider

    if _decide is None:
        _decide = default_decider()  # Jev with the rules as fallback, as live (JEV_ENABLED=0: rules only)
    from app.agent.trigger import REAL_USE_DWELL_S

    state = {"min_dwell_s": REAL_USE_DWELL_S, **state}  # labels describe real use, not the 30 s demo setting
    started = time.perf_counter()
    d = await _decide(state)
    return {"intervention": d.intervention, "help_kind": d.help_kind,
            "latency_ms": (time.perf_counter() - started) * 1000, "source": d.source}


TUTOR_GATE_TASK = """\
You are a study tutor watching a student read a lecture PDF. Decide whether to interrupt them now.
Options for intervention: stay_silent, offer_help_softly, step_in_now (step in only after a wrong quiz
answer or a finished handwritten solution). Options for help_kind: check_handwritten_work,
explain_current_passage, ask_quick_check_question, review_weak_topic. Do not interrupt more than once a
minute; a dismissed offer doubles that. Interrupting too often is worse than staying silent.

State: {state}

Reply with JSON only: {{"intervention": "...", "help_kind": "..." or null}}"""


async def tutor_decision(state: dict) -> dict:
    """Baseline: the same decision made by the Tutor's model in one call (latency comparison)."""
    started = time.perf_counter()
    msg = await AnthropicLLM().complete(
        system="You make one decision and reply with JSON only.",
        messages=[{"role": "user", "content": TUTOR_GATE_TASK.format(state=json.dumps(state, ensure_ascii=False))}],
        max_tokens=1000,
    )
    text = "".join(b.text for b in msg.content if b.type == "text")
    m = re.search(r"\{.*\}", text, re.DOTALL)
    got = json.loads(m.group(0)) if m else {}
    return {"intervention": got.get("intervention", "stay_silent"), "help_kind": got.get("help_kind"),
            "latency_ms": (time.perf_counter() - started) * 1000, "source": "tutor"}
