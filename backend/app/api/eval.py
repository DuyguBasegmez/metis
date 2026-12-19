"""Owner: C. Latest eval results for the /eval page (SCOPE-v2.md 9)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter()

LATEST = Path(__file__).resolve().parents[2] / "eval" / "results" / "latest.json"


@router.get("/eval")
async def latest_eval() -> dict:
    """{ts, table_md, results}: written by `python -m eval.run`."""
    if not LATEST.is_file():
        raise HTTPException(404, "No eval run yet: run `python -m eval.run`")
    data = json.loads(LATEST.read_text(encoding="utf-8"))
    return {"ts": data.get("ts"), "table_md": data.get("table_md", ""), "results": data.get("results", {})}
