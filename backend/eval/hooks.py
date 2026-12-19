"""Owner: C. The hooks B provides for the eval (SCOPE-v2.md 9: "B provides hooks").

B puts these async functions in `app/agent/eval_hooks.py`. Each one is optional: a missing hook
makes its suite show "skipped", it never breaks the run.

    async def transcribe_lines(image_png: bytes, n_lines: int | None) -> list[str]
        The vision transcription used by check-my-work ("I read: ..."), one string per line.

    async def vision_only_first_error(image_png: bytes, n_lines: int | None) -> int | None
        Ablation: ask the vision model alone which line (1-based) has the first mistake, no Verifier.
        None = "no mistake".

    async def trigger_decision(state: dict) -> dict
        Run the trigger gate on one scenario state (eval/data/trigger_scenarios.json).
        Return {"intervention": str, "help_kind": str | None, "latency_ms": float, "source": "jev" | "rules" | "tutor"}.

    async def tutor_decision(state: dict) -> dict
        Optional baseline: the same decision made by the Tutor alone (for the latency comparison).
        Same return shape.

    async def generate_hint(sample: dict, verify_result: dict) -> str
        The hint the Tutor gives for a check-my-work sample (lines, kind, first_error) after the Verifier ran.
"""

from __future__ import annotations

import importlib
from typing import Any, Callable

HOOK_MODULE = "app.agent.eval_hooks"


def get_hook(name: str) -> Callable[..., Any] | None:
    try:
        mod = importlib.import_module(HOOK_MODULE)
    except ImportError:
        return None
    fn = getattr(mod, name, None)
    return fn if callable(fn) else None
