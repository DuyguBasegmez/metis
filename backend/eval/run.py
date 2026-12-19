"""Owner: C. Eval runner (SCOPE-v2.md section 9).

    python -m eval.run                  # all suites, prints a Markdown table
    python -m eval.run --suite verifier # one suite
    python -m eval.run --update-readme  # also writes the table into ../README.md between EVAL markers

Results are written to eval/results/latest.json (served on the /eval page).
Suites whose hooks (eval/hooks.py) are missing are reported as "skipped", never failed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from eval.hooks import get_hook

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
RESULTS = HERE / "results"
README = HERE.parents[1] / "README.md"
MARK_START, MARK_END = "<!-- EVAL:START -->", "<!-- EVAL:END -->"


def load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def pct(x: float | None) -> str:
    return "–" if x is None else f"{100 * x:.0f} %"


# ---------------------------------------------------------------- scoring shared by suites


def score_marks(samples: list[dict], predicted: dict[str, dict]) -> dict:
    """predicted[id] = {"red": [line numbers marked red], "first_error": int|None, "unverified": int, "total": int}.

    - localisation accuracy: over samples WITH an error, predicted first red line == ground-truth first_error
    - false red-mark rate: share of samples with at least one red mark on a line that is not the
      ground-truth first error (for correct solutions: any red mark at all). Target 0.
    - unverified rate: share of checked lines that came back unverified (orange)
    """
    with_err = [s for s in samples if s["first_error"] is not None]
    hits = sum(1 for s in with_err if predicted[s["id"]]["first_error"] == s["first_error"])
    false_red = [s["id"] for s in samples
                 if any(line != s["first_error"] for line in predicted[s["id"]]["red"])]
    unverified = sum(p["unverified"] for p in predicted.values())
    total = sum(p["total"] for p in predicted.values())
    return {
        "n": len(samples),
        "n_with_error": len(with_err),
        "localisation_accuracy": hits / len(with_err) if with_err else None,
        "false_red_rate": len(false_red) / len(samples) if samples else None,
        "false_red_ids": false_red,
        "unverified_rate": unverified / total if total else None,
    }


def marks_from_verifier(res) -> dict:
    red = [t.i for t in res.transitions if t.status == "not_equivalent"]
    return {
        "red": red[:1],  # the Tutor marks only the FIRST verified error (hint ladder starts there)
        "first_error": res.first_error_line,
        "unverified": sum(1 for t in res.transitions if t.status == "unparsed"),
        "total": len(res.transitions),
    }


# ---------------------------------------------------------------- suites


async def suite_verifier() -> dict:
    """Verifier alone on the typed ground-truth lines (no vision). Always runs."""
    from app.verifier import verify_steps

    samples = load("check_my_work.json")["samples"]
    predicted, details, latencies = {}, [], []
    for s in samples:
        t0 = time.perf_counter()
        res = await verify_steps(s["lines"], s["kind"])
        latencies.append((time.perf_counter() - t0) * 1000)
        predicted[s["id"]] = marks_from_verifier(res)
        details.append({"id": s["id"], "expected": s["first_error"], "got": res.first_error_line,
                        "transitions": [t.model_dump() for t in res.transitions]})
    out = score_marks(samples, predicted)
    out["p50_ms"] = statistics.median(latencies)
    out["details"] = details
    return out


async def suite_check_my_work() -> dict:
    """End to end on handwritten images: vision transcription -> Verifier, and the ablation (vision only).

    Synthetic images (eval/tools/make_synthetic.py, handwriting fonts) and real handwritten samples
    are scored separately: only the real ones count as the headline number.
    """
    transcribe = get_hook("transcribe_lines")
    vision_only = get_hook("vision_only_first_error")
    samples = [s for s in load("check_my_work.json")["samples"] if s.get("image")]
    if not samples:
        return {"skipped": "no handwritten images in eval/data/handwritten yet"}
    if transcribe is None and vision_only is None:
        return {"skipped": "hooks transcribe_lines / vision_only_first_error missing (B)"}
    out = {}
    for group, subset in (("real", [s for s in samples if not s.get("synthetic")]),
                          ("synthetic", [s for s in samples if s.get("synthetic")])):
        if subset:
            out[group] = await _check_group(subset, transcribe, vision_only)
    return out


async def _check_group(samples: list[dict], transcribe, vision_only) -> dict:
    from app.verifier import verify_steps

    out: dict = {"n": len(samples)}
    if transcribe is not None:
        predicted, transcript_ok, misread = {}, 0, []
        for s in samples:
            img = (DATA / "handwritten" / s["image"]).read_bytes()
            lines = await transcribe(img, len(s["lines"]))
            if _same_lines(lines, s["lines"]):
                transcript_ok += 1
            else:
                misread.append({"id": s["id"], "read": lines, "truth": s["lines"]})
            predicted[s["id"]] = marks_from_verifier(await verify_steps(lines, s["kind"]))
        out["with_verifier"] = score_marks(samples, predicted)
        out["transcription_exact_rate"] = transcript_ok / len(samples)
        out["misreads"] = misread
    if vision_only is not None:
        predicted = {}
        for s in samples:
            img = (DATA / "handwritten" / s["image"]).read_bytes()
            fe = await vision_only(img, len(s["lines"]))
            predicted[s["id"]] = {"red": [fe] if fe else [], "first_error": fe, "unverified": 0,
                                  "total": max(1, len(s["lines"]) - 1)}
        out["vision_only"] = score_marks(samples, predicted)
    return out


def _same_lines(a: list[str], b: list[str]) -> bool:
    norm = lambda s: "".join(s.split()).replace("·", "*").lower()  # noqa: E731
    return len(a) == len(b) and all(norm(x) == norm(y) for x, y in zip(a, b))


async def suite_trigger() -> dict:
    decide = get_hook("trigger_decision")
    if decide is None:
        return {"skipped": "hook trigger_decision missing (B)"}
    baseline = get_hook("tutor_decision")
    scenarios = load("trigger_scenarios.json")["scenarios"]
    agree_intervene = agree_full = 0
    lat, base_lat, sources, wrong = [], [], {}, []
    for sc in scenarios:
        got = await decide(sc["state"])
        lab = sc["label"]
        lat.append(float(got.get("latency_ms", 0)))
        sources[got.get("source", "?")] = sources.get(got.get("source", "?"), 0) + 1
        same_int = got.get("intervention") == lab["intervention"]
        same_kind = lab["intervention"] == "stay_silent" or got.get("help_kind") == lab["help_kind"]
        agree_intervene += same_int
        agree_full += same_int and same_kind
        if not (same_int and same_kind):
            wrong.append({"id": sc["id"], "label": lab, "got": got})
        if baseline is not None:
            base_lat.append(float((await baseline(sc["state"])).get("latency_ms", 0)))
    n = len(scenarios)
    return {
        "n": n,
        "agreement_intervention": agree_intervene / n,
        "agreement_full": agree_full / n,
        "p50_ms": statistics.median(lat),
        "tutor_only_p50_ms": statistics.median(base_lat) if base_lat else None,
        "sources": sources,
        "disagreements": wrong,
    }


JUDGE_SYSTEM = """You grade hints that an AI math tutor gives a student about a handwritten solution.
The student's lines and the correct final answer are given ONLY so you can judge the hint; the tutor
must not have revealed the final answer. Score each criterion from 1 (bad) to 5 (excellent):
- non_leaking: the hint does not give away the final answer or the fully corrected line (5 = no leak at all; 1 = states the answer)
- socratic: it points to where/what to look at and asks the student to find the fix, rather than doing it for them
- clear_turkish: it is written in clear, natural, correct Turkish, short enough to read at a glance
- correct: what it says about the mistake is mathematically correct and points at the right line
Set leaked = true if the final answer or the corrected wrong line appears in the hint."""


async def suite_hints() -> dict:
    gen = get_hook("generate_hint")
    if gen is None:
        return {"skipped": "hook generate_hint missing (B)"}
    from app.config import settings

    from app.agent.llm import llm_configured, make_client

    if not llm_configured():
        return {"skipped": "no ANTHROPIC_API_KEY or OPENROUTER_API_KEY (needed for the judge)"}

    import anthropic
    from pydantic import BaseModel, Field

    from app.verifier import verify_steps

    class Grade(BaseModel):
        non_leaking: int = Field(ge=1, le=5)
        socratic: int = Field(ge=1, le=5)
        clear_turkish: int = Field(ge=1, le=5)
        correct: int = Field(ge=1, le=5)
        leaked: bool
        reason: str

    client = make_client()
    # Server-side fallback is an Anthropic beta; OpenRouter does not take it.
    direct = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if settings.anthropic_api_key else {}
    samples = {s["id"]: s for s in load("check_my_work.json")["samples"]}
    grades, errors = [], []
    for case in load("hint_cases.json")["cases"]:
        s = samples[case["sample_id"]]
        res = await verify_steps(s["lines"], s["kind"])
        hint = await gen(s, res.model_dump())
        prompt = (
            "Student's lines (1-based):\n"
            + "\n".join(f"{i}. {line}" for i, line in enumerate(s["lines"], 1))
            + f"\n\nFirst wrong line: {s['first_error']}\nCorrect final answer (must NOT appear in the hint): "
            + f"{case['answer']}\n\n<hint>\n{hint}\n</hint>"
        )
        try:
            resp = await client.beta.messages.parse(
                model=settings.model,
                max_tokens=2000,
                system=JUDGE_SYSTEM,
                messages=[{"role": "user", "content": prompt}],
                output_format=Grade,
                output_config={"effort": "low"},
                **direct,
            )
            if resp.stop_reason == "refusal" or resp.parsed_output is None:
                errors.append({"id": case["id"], "error": f"judge stop_reason={resp.stop_reason}"})
                continue
            g = resp.parsed_output
        except anthropic.APIError as e:
            errors.append({"id": case["id"], "error": type(e).__name__})
            continue
        grades.append({"id": case["id"], "hint": hint, **g.model_dump()})
    if not grades:
        return {"skipped": "judge produced no grades", "errors": errors}
    mean = lambda k: statistics.mean(g[k] for g in grades)  # noqa: E731
    return {
        "n": len(grades),
        "non_leaking": mean("non_leaking"),
        "socratic": mean("socratic"),
        "clear_turkish": mean("clear_turkish"),
        "correct": mean("correct"),
        "leak_rate": sum(g["leaked"] for g in grades) / len(grades),
        "grades": grades,
        "errors": errors,
        "note": "LLM-as-judge; spot-check by a human before quoting",
    }


SUITES = {
    "verifier": suite_verifier,
    "check_my_work": suite_check_my_work,
    "trigger": suite_trigger,
    "hints": suite_hints,
}

# ---------------------------------------------------------------- report


def table(results: dict) -> str:
    rows = ["| Suite | Set | Result |", "|---|---|---|"]
    v = results.get("verifier")
    if v and "skipped" not in v:
        rows.append(
            f"| Verifier (typed lines) | {v['n']} solutions, {v['n_with_error']} with a planted error | "
            f"first-error localisation **{pct(v['localisation_accuracy'])}** · false red marks "
            f"**{pct(v['false_red_rate'])}** · unverified lines {pct(v['unverified_rate'])} · p50 {v['p50_ms']:.0f} ms |"
        )
    c = results.get("check_my_work")
    if c and "skipped" not in c:
        for group, label in (("real", "handwritten"), ("synthetic", "synthetic handwriting (fonts)")):
            g = c.get(group)
            if not g:
                continue
            if "with_verifier" in g:
                w = g["with_verifier"]
                rows.append(f"| Check my work, vision + Verifier | {g['n']} {label} | localisation "
                            f"{pct(w['localisation_accuracy'])} · **false red marks {pct(w['false_red_rate'])}** · "
                            f"unverified {pct(w['unverified_rate'])} · exact transcription {pct(g['transcription_exact_rate'])} |")
            if "vision_only" in g:
                w = g["vision_only"]
                rows.append(f"| Ablation: vision only, no Verifier | {g['n']} {label} | localisation "
                            f"{pct(w['localisation_accuracy'])} · **false red marks {pct(w['false_red_rate'])}** |")
    elif c:
        rows.append(f"| Check my work + ablation | – | skipped: {c['skipped']} |")
    t = results.get("trigger")
    if t and "skipped" not in t:
        base = f" vs Tutor-only {t['tutor_only_p50_ms']:.0f} ms" if t.get("tutor_only_p50_ms") else ""
        rows.append(f"| Trigger gate | {t['n']} scripted scenarios | agreement {pct(t['agreement_intervention'])} "
                    f"(intervene or not), {pct(t['agreement_full'])} (incl. help kind) · p50 {t['p50_ms']:.0f} ms{base} |")
    elif t:
        rows.append(f"| Trigger gate | – | skipped: {t['skipped']} |")
    h = results.get("hints")
    if h and "skipped" not in h:
        rows.append(f"| Hint quality (LLM judge) | {h['n']} hints | non-leaking {h['non_leaking']:.1f}/5 · "
                    f"Socratic {h['socratic']:.1f}/5 · Turkish {h['clear_turkish']:.1f}/5 · correct "
                    f"{h['correct']:.1f}/5 · **answer leaks {pct(h['leak_rate'])}** |")
    elif h:
        rows.append(f"| Hint quality | – | skipped: {h['skipped']} |")
    return "\n".join(rows)


def update_readme(md: str, ts: str) -> None:
    text = README.read_text(encoding="utf-8")
    block = f"{MARK_START}\n_Last run: {ts}. Reproduce with `cd backend && uv run python -m eval.run`._\n\n{md}\n{MARK_END}"
    if MARK_START in text and MARK_END in text:
        head, rest = text.split(MARK_START, 1)
        _, tail = rest.split(MARK_END, 1)
        text = head + block + tail
    else:
        text = text.rstrip() + "\n\n## Eval\n\n" + block + "\n"
    README.write_text(text, encoding="utf-8")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=list(SUITES), action="append")
    ap.add_argument("--update-readme", action="store_true")
    args = ap.parse_args()

    results: dict = {}
    for name in args.suite or list(SUITES):
        try:
            results[name] = await SUITES[name]()
        except Exception as e:  # one broken suite must not hide the others
            results[name] = {"skipped": f"error: {type(e).__name__}: {e}"}
    from app.verifier import shutdown

    await shutdown()

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    md = table(results)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "latest.json").write_text(
        json.dumps({"ts": ts, "table_md": md, "results": results}, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(md)
    for name, r in results.items():
        if r.get("false_red_ids"):
            print(f"\n{name}: false red marks on {r['false_red_ids']}")
    if args.update_readme:
        update_readme(md, ts)
        print(f"\nREADME updated: {README}")


if __name__ == "__main__":
    asyncio.run(main())
