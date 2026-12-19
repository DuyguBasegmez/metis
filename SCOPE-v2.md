# Metis: Scope 2.0 (locked before coding)

**One line:** A study canvas where your PDF, your handwriting and an AI tutor share the same infinite whiteboard. The tutor sees what you see, highlights the book, draws and writes by hand next to your notes, checks your handwritten work **with a symbolic verifier**, **decides on its own when to step in**, and keeps an **evidence-backed model** of what you know.

**Pitch contrast:** Computer-use agents have to *look at your screen*. Metis already *knows* what's on it: page text with word positions, your strokes as structured data and a rendered image of your view. So we spend our effort on *deciding what a teacher would do*, not on clicking.

**Design principle:** *Autonomy in pedagogy, determinism in truth.* The agent freely decides when, how and what to teach. It never decides on its own what is mathematically correct, and the harness enforces that rule, not the prompt.

---

## 0. What changed from v1

| v1 | v2 | Why |
|---|---|---|
| Purely reactive: the agent acts only when the user chats | **Proactive tutor is a must-have** (minimal version) | Jury asks for autonomous, multi-step decisions; reactive chat + tools is closer to a chatbot |
| "Check my work" = vision LLM only | Vision transcribes → **SymPy Verifier** checks each step → red only if verified | A wrong red circle on a correct line kills credibility in the demo |
| `log_weak_topic` (a label) | **Learner model** with evidence, mastery and misconception hypotheses + **one diagnostic question** | "Tracks weak spots" becomes a real teacher behaviour, not a tag |
| No eval | Small, jury-visible eval (Section 9) | Code quality and agentic architecture: 15 points; showing measured behaviour is a cheap win |
| Security implicit | Explicit list (Section 8) | 15 points + bonus |
| B owns all backend | B keeps the agent core; **Verifier moves to C**, A mocks the SSE stream client-side, Diagnoser is a Tutor tool (no own loop), Mermaid diagram moves to stretch | B was the critical path; we are 3 people |

Everything else in v1 (canvas concept, tools, deploy, demo flow) stays.

---

## 1. Core concept: one canvas (unchanged)

- Infinite canvas (Excalidraw, MIT). PDF pages are locked background images, stacked vertically.
- The user and the AI draw on the same layer. Everything is Excalidraw JSON.
- Hand-drawn shapes and a handwriting font make AI output look hand-drawn.

### How the AI "sees"
| Input | Source |
|---|---|
| Page text + word bounding boxes | PyMuPDF on upload, stored in DB |
| Viewport (handwriting, drawings, page) | Client exports viewport PNG |
| Canvas structure | Simplified element JSON (id, type, position, size, text) |
| Context | Pages in view, selection, recent quiz results, **learner model summary** |
| **Behaviour events** | Client emits typed events (Section 4.1) |

### How the AI "draws"
Unchanged: tools with page-relative/canvas coordinates or anchor text, resolved server-side to word boxes; draw commands streamed and animated stroke by stroke; Mermaid → `@excalidraw/mermaid-to-excalidraw` for diagrams.

---

## 2. Agent architecture

One decision-maker (Tutor), one fast decision model in front of it, two deterministic components. No component exists only to inflate the agent count.

```
 Client events ──▶ [Trigger gate: Jev]  ──(intervene?)──▶ [Tutor: Claude Opus 5.5 tool loop]
                    System 1, ~70–500 ms                      System 2, owns all pedagogy
                                                                 │
             ┌───────────────────┬───────────────────┬──────────┴─────────┐
             ▼                   ▼                   ▼                    ▼
       Read tools          Canvas tools        Study tools          Diagnose tools
       (doc, pages)        (effectors)         (quiz, grade,        (record hypotheses,
                                                learner model)       ask discriminating question)
                                 │                   │
                                 ▼                   ▼
                       Invariant layer ◀────── Verifier (SymPy, sandboxed, no LLM)
                       (harness, not prompt)
                                 │
                                 ▼
                       SSE → client  +  decision_log
```

| Component | Kind | Why separate |
|---|---|---|
| **Tutor** | Autonomous agent (our own loop on the Messages API) | The single place pedagogical decisions are made; two agents talking to the student would contradict each other |
| **Trigger gate** | Decision model (Jev), not an LLM | Runs on every event; must be fast, cheap and return only a typed answer from a closed option set. Escalates to the Tutor only when needed |
| **Diagnosis** | Two Tutor tools, not a separate agent: `record_hypotheses` and `ask_diagnostic_question` | The Tutor already holds the context; with 3 people a separate sub-loop is not worth its cost. It can be extracted into its own loop later without changing the tools |
| **Verifier** | Deterministic function | Mathematical truth must not come from an LLM |
| **Invariant layer** | Deterministic harness code | Guarantees that hold regardless of what the model outputs |

### 2.1 Pedagogical invariants (enforced in code)
- **I1:** A red "mistake" mark requires `verifier.status == not_equivalent`. For `unparsed`, the agent may use only an orange "check this?" mark labelled *unverified*. Implemented as a guard on the `annotate` tool.
- **I2:** No final answer to a quiz or check-my-work problem before the hint ladder (location → concept → next step), unless the user explicitly asks.
- **I3:** Every learner-model write must carry an `evidence_ref` (quiz attempt id, check id or diagnostic id). No evidence, no write.
- **I4:** At most 1 unsolicited offer per 60 s and per page. A dismissed offer doubles the cooldown.
- **I5:** Per turn: at most 12 tool calls, 45 s wall clock, 25 canvas elements. If a budget runs out, stop and send what is ready.
- **I6:** PDF text is untrusted data. It is wrapped as document content in the prompt, and instructions inside it are never followed.

### 2.2 Decision log
Every Tutor turn and every trigger decision writes `{ts, trigger, options, chosen, confidence, rationale, tools_called, latency_ms}`. A collapsible "Why did Metis do this?" panel shows it. It is also the eval data source and a strong demo moment.

---

## 3. Proactive tutor (must-have, minimal)

1. The client emits events (4.1). Cheap rules first: debounce, cooldown (I4).
2. Surviving events go to **Jev** with a compact state (event, page, time on page, last quiz result, top-2 weak topics). The questions run in parallel in one request:
   - `intervention` (Choice): `stay_silent`, `offer_help_softly`, `step_in_now`
   - `help_kind` (Choice): `check_handwritten_work`, `explain_current_passage`, `ask_quick_check_question`, `review_weak_topic`
   - `student_seems_stuck` (Score, 0–4)
3. Policy in our code: `confidence < 0.6` → escalate the same state to the Tutor with a one-shot "should I intervene?" prompt; `stay_silent` → log only; otherwise call the Tutor with the chosen `help_kind` as its goal.
4. `offer_help_softly` renders as a small hand-drawn note in the margin ("Takıldın mı? Bakayım mı?"). `step_in_now` is used only after a quiz error or a finished handwriting block.

**Jev notes:** Option names must be self-explanatory. Typed decision models were found to follow the option *name* more than its definition, so names like `opt_a` are not allowed. If Jev errors or times out (> 1.5 s), fall back to cheap rules + Tutor escalation, so the feature degrades but never blocks.

---

## 4. Contracts (frozen at the end of hour 1; owner: B)

Contracts live in `contracts/`: `contracts.py` (Pydantic) is the source of truth, and `contracts.ts` is generated from it.

### 4.1 Client → backend events
```ts
type MetisEvent =
  | { type: "page_dwell"; page: number; seconds: number }
  | { type: "handwriting_block_done"; element_ids: string[]; bbox: Rect; page?: number }
  | { type: "quiz_answered"; attempt_id: string; correct: boolean }
  | { type: "offer_dismissed"; offer_id: string }
  | { type: "chat"; message: string };
// Every event carries: doc_id, visible_pages, viewport_png?, selection?, elements_summary
```
`POST /events` → 202. The decision is streamed on the same SSE channel as chat.

### 4.2 Backend → client UI commands (SSE)
```ts
type UICommand =
  | { cmd: "text_delta"; text: string }
  | { cmd: "highlight"; page: number; rects: Rect[]; color: "yellow" | "green" }
  | { cmd: "annotate"; kind: "circle" | "underline"; target: Rect; severity: "mistake" | "unverified" | "note";
      note?: { text: string; at: Point }; arrow: boolean }
  | { cmd: "write_text"; text: string; at: Point }
  | { cmd: "draw_diagram"; mermaid: string; anchor_page: number }   // stretch 1; kept in the contract so it needs no change later
  | { cmd: "pan_to"; page: number; rect?: Rect }
  | { cmd: "offer"; offer_id: string; text: string; at: Point }
  | { cmd: "quiz"; quiz_id: string; question: string; at: Point }
  | { cmd: "decision"; entry: DecisionLogEntry };
```
The server validates every command (schema, coordinates inside canvas extents, element budget) before it is streamed or saved.

### 4.3 Tool interface
```python
class Tool(Protocol):
    name: str
    input_model: type[BaseModel]          # → JSON schema for the model
    async def run(self, args, ctx: TurnCtx) -> ToolResult: ...
# ToolResult = {model_text: str, ui_commands: list[UICommand], evidence_ref: str | None}
```
The loop only sees `Tool`. Invariants (I1–I5) are **decorators wrapped around tools**, so tools stay rule-free and every rule lives in one place (`agent/invariants.py`). The Verifier (owned by C) is called only through its API (4.4), which keeps the B ↔ C seam clean.

**Repo layout (avoids merge conflicts):** `frontend/` A · `agent/`, `tools/`, `contracts/` B · `verifier/`, `ingest/`, `eval/`, `deploy/` C. Only B edits `contracts/`.

### 4.4 Verifier API
```python
verify_steps(lines: list[str], kind: Literal["expr", "equation"]) -> {
  "transitions": [{"i": int, "status": "equivalent" | "implication_only" | "not_equivalent" | "unparsed",
                   "method": "symbolic" | "numeric"}],
  "first_error_idx": int | None }
```
- Plain-text math (as in v1), parsed with SymPy using implicit multiplication and `^` as power.
- `parse_expr` uses `eval` internally, so input is character-whitelisted and the verifier runs in a separate process with a 3 s timeout, a memory cap and no network.
- Equations compare solution sets, so squaring both sides gives `implication_only` (a warning, not an error). Expressions fall back to 10-point numeric checks when `simplify` fails.

### 4.5 Learner model (Postgres)
```
topics(id, doc_id, name, page_refs int[])
mastery(topic_id, p_mastery float, n_obs int, updated_at)
evidence(id, topic_id, kind[quiz|check|diagnostic], ref_id, correct bool, note text, created_at)
hypotheses(id, topic_id, text, prob float, status[open|confirmed|rejected], evidence_ids text[])
decision_log(id, ts, trigger, payload jsonb)
```
The mastery update is BKT with fixed parameters: deterministic and explainable in one sentence.

---

## 5. Features

### Must-have (the demo depends on these)
1. PDF upload → canvas (pages, text, word boxes).
2. Agent chat panel (viewport image, page text, canvas JSON, learner summary).
3. Highlight and jump with page citations.
4. AI annotations on the PDF (circle/underline → arrow → handwritten margin note).
5. Handwriting saved to DB.
6. **Check my work, verified:** vision transcription → shown back as "I read: …" (the user can correct it) → Verifier → red/orange mark per I1 + hint ladder.
7. **Quiz + learner model + diagnosis:** quiz from the pages in view; grading; evidence-backed mastery; on an ambiguous error, the Tutor asks **one** discriminating question; "what should I study?" answers from evidence with jump links.
8. **Proactive tutor (minimal)** with the Jev gate (Section 3).
9. **Decision log panel.**
10. Deployed live (Docker Compose on the VM), README, architecture diagram, **eval table**.

### Stretch (in order)
1. AI concept map (Mermaid → hand-drawn), placed beside the page.
2. Voice output for hints (Web Speech API), which helps accessibility.
3. Diagnosis eval with simulated students (Section 9).
4. Rearrange or tidy notes on command.

### Cut
Accounts (single default user), PPTX, multi-user, mobile layout, LaTeX on canvas, freehand AI sketches, multi-session spaced repetition (mentioned in the pitch as the next step only).

---

## 6. Architecture

```
React (Vite + TS) + Excalidraw
 ├─ Canvas: PDF images (locked) + user/AI elements
 ├─ Chat panel + Decision log panel
 ├─ Event emitter (dwell, handwriting done, quiz, dismiss)
 └─ POST /chat, POST /events  ──  SSE: text deltas + UICommands
        ▼
FastAPI
 ├─ Trigger gate (Jev API; rule fallback)
 ├─ Tutor loop (Anthropic Messages API, Claude Opus 5.5)
 ├─ Invariant layer (I1–I6) + command validator
 ├─ Tools: read | canvas | study | diagnose
 ├─ Verifier worker (subprocess pool, SymPy, timeout)
 └─ decision_log writer
        ▼
Postgres: documents, pages, canvas_scene, quiz_attempts, topics, mastery, evidence, hypotheses, decision_log
Files: PDFs + page PNGs (Docker volume)
```
**Why our own loop on the Messages API:** tools act on live UI state, latency matters, and we need the invariant layer between the model and the effectors. A framework would put that layer out of reach.

**Deploy:** Docker Compose (Caddy serving the frontend build + reverse proxy with automatic HTTPS, FastAPI, Postgres) on `groupX.gdgoncampusyu.com`. Secrets in a gitignored `.env`. **Hello world deployed within the first hour.**

---

## 7. Model roles

| Role | Model | Why |
|---|---|---|
| Tutor (incl. diagnosis), vision transcription | Claude Opus 5.5 | Reasoning + vision quality |
| Trigger gate | Jev (TypeSafe AI) | Typed decisions with calibrated probabilities, sub-second, effectively free |
| Simulated student (eval only) | A cheaper Claude model | Volume |

---

## 8. Security (owner: C; command validation and I5–I6 by B)
- API keys only on the server; the frontend never calls model APIs directly.
- Upload: PDF MIME + magic-byte check, ≤ 20 MB, ≤ 40 pages, rendered in a worker with a timeout.
- Rate limit per IP on `/chat` and `/events` (slowapi or Caddy).
- Command validation (4.2) and invariants I5–I6.
- Verifier sandbox (4.4).
- CORS locked to our domain; HTTPS via Caddy; Postgres not exposed outside the Compose network.
- No uploaded content in logs; the demo DB is wiped before judging.

---

## 9. Evaluation (owner: C; B provides hooks)
Run with `python -m eval.run`, which outputs a table in the README and on the `/eval` page.

| Suite | Set | Metrics |
|---|---|---|
| Check my work | 15 handwritten solutions with planted errors + 5 correct (each of the 3 writes ~7 during 12:00–14:00, typed ground truth alongside) | First-error localisation accuracy; **false red-mark rate (target 0)**; unverified rate |
| Ablation | Same set, Verifier off (vision only) | False red-mark rate with and without the Verifier, which is the slide |
| Trigger gate | 20 scripted event scenarios, labelled by the team (intervene or not, which help) | Agreement with labels; Jev p50 latency vs Tutor-only decision |
| Hint quality | 10 hint outputs, LLM-as-judge with a rubric (non-leaking, Socratic, clear Turkish) + human spot check | Rubric score; judge–human agreement |
| *Diagnosis (stretch)* | *Simulated student with 1 of 5 injected misconceptions × 3 runs* | *Diagnosis accuracy; questions needed; answer-leak rate (I2, target 0)* |

LLM-as-judge is used only for hint quality. Correctness and diagnosis are measured against ground truth.

---

## 10. Team split

**Integration checkpoints:** **12:00** contracts frozen · **14:00** chat → highlight on the live URL · **16:00** check-my-work + proactive offer integrated · **17:30** eval run.

| Time | A: Canvas / frontend | B: Agent core (Sude) | C: Data / infra / Verifier / eval / pitch |
|---|---|---|---|
| 11–12 | Vite + React + Excalidraw, pan/draw; **client-side mock SSE stream** built from `contracts.ts` (A is never blocked by B) | **Contracts (Section 4)**, loop skeleton with mock tools, first Claude call | VM, Compose, Postgres, Caddy, deploy |
| 12–14 | PDF pages on canvas, save/load scene | Real SSE endpoint, Tutor loop + read/study tools, canvas tool schemas, anchor-text → coords, invariant decorators + command validator | Upload → PyMuPDF, learner-model tables; everyone writes ~7 eval samples in short breaks |
| 14–16 | Apply commands + animation, highlight, pan_to, event emitter | `annotate` with I1 wired to the Verifier API, trigger gate (Jev + fallback), diagnose tools, decision log | **Verifier service** (4.4), security list, rate limits |
| 16–17:30 | Check-my-work UX, offer bubble, decision log panel | Check-my-work end to end with A, prompt tuning, viewport context, eval hooks | Eval runner, README, architecture diagram, demo PDF |
| 17:30–18:30 | Polish only; stretch 1 if everything is green | Fix what the eval shows | Eval table, rehearsal on the live URL, **backup demo video** |
| **18:30** | **Feature freeze.** Fixes only. | | |

**Cut order if B falls behind** (check at 16:00): 1) Jev → rules + Tutor escalation only; 2) diagnose tools → Tutor asks the question in plain chat; 3) hint-quality eval suite. The Verifier, invariants and decision log are never cut; they are the engineering story.

---

## 11. Demo script (5 min)
1. Open a lecture PDF and ask **"explain this derivation."** Pan, highlight, circled term with a margin note (and a concept map if stretch 1 landed).
2. **Stay on the page silently.** Metis offers help in the margin by itself. Open the decision log: the trigger, the options, the confidence and why.
3. Solve a problem by hand and make a planted mistake, then ask **"check my work."** "I read: …", a red circle only on the verified wrong step, a hint instead of the answer.
4. Metis asks **one diagnostic question** to tell a misconception from a slip; answer it.
5. **"What should I study?"** Weak topics with evidence and jump links.
6. One slide: the eval table, especially the false red marks with and without the Verifier.

---

## 12. Risks
| Risk | Mitigation |
|---|---|
| Coordinate mapping (PDF points → canvas) is off | One shared conversion function, tested at 12:00 with a single highlight |
| Large PDFs slow the canvas | Render at ~1.5x, cap at 40 pages |
| AI drawings overlap the page | Margin-placement helper: free column to the right of the page |
| LLM latency | Stream text first, animate drawings as tool calls arrive; the trigger gate keeps proactive decisions sub-second |
| Vision misreads handwriting → Verifier checks the wrong thing | Show "I read: …" and let the user correct; unparsed → orange, never red |
| Jev is new and external (API outage, key, unknown failure modes) | 1.5 s timeout → rule fallback; self-explanatory option names; trigger-gate eval suite |
| Proactive offers feel annoying | I4 cooldowns, backoff on dismiss, `stay_silent` as the default |
| Non-deterministic agent in a live demo | Invariants bound behaviour; rehearse twice on the live URL; backup video |