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
| **Behaviour events** | Client emits typed events (Section 4.4) |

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
- **I2:** No final answer to a quiz or check-my-work problem before the hint ladder (location → concept → next step), unless the user explicitly asks. *This one cannot be a tool decorator, because the answer would come out in the model's text: it is enforced by the prompt and measured by the eval (answer-leak rate).*
- **I3:** Every learner-model write must carry an `evidence_ref` (quiz attempt id, check id or diagnostic id). No evidence, no write.
- **I4:** At most 1 unsolicited offer per 60 s and per page. A dismissed offer doubles the cooldown.
- **I5:** Per turn: at most 12 tool calls, 45 s wall clock, 25 canvas elements. If a budget runs out, stop and send what is ready.
- **I6:** PDF text is untrusted data. It is wrapped as document content in the prompt, and instructions inside it are never followed.

### 2.2 Decision log
Every Tutor turn and every trigger decision writes `{ts, trigger, options, chosen, confidence, rationale, tools_called, latency_ms}`. A collapsible "Why did Metis do this?" panel shows it. It is also the eval data source and a strong demo moment.

---

## 3. Proactive tutor (must-have, minimal)

1. The client emits events (4.4). Cheap rules first: debounce, cooldown (I4).
2. Surviving events go to **Jev** with a compact state (event, page, time on page, last quiz result, top-2 weak topics). The questions run in parallel in one request:
   - `intervention` (Choice): `stay_silent`, `offer_help_softly`, `step_in_now`
   - `help_kind` (Choice): `check_handwritten_work`, `explain_current_passage`, `ask_quick_check_question`, `review_weak_topic`
   - `student_seems_stuck` (Score, 0–4)
3. Policy in our code: `confidence < 0.6` → escalate the same state to the Tutor with a one-shot "should I intervene?" prompt; `stay_silent` → log only; otherwise call the Tutor with the chosen `help_kind` as its goal.
4. `offer_help_softly` renders as a small hand-drawn note in the margin ("Takıldın mı? Bakayım mı?"). `step_in_now` is used only after a quiz error or a finished handwriting block.

**Jev notes:** Option names must be self-explanatory. Typed decision models were found to follow the option *name* more than its definition, so names like `opt_a` are not allowed. If Jev errors or times out (> 1.5 s), fall back to cheap rules + Tutor escalation, so the feature degrades but never blocks.

---

## 4. Contracts (owner: B)

**Source of truth:** the Pydantic models in `backend/app/contracts/`. The frontend types in `frontend/src/contracts.ts` are generated from them (`npm run gen:contracts` in `frontend/`, which runs `python -m app.contracts.export` and `json-schema-to-typescript`). Never edit the generated file by hand.

**Changing the contract:** edit the Pydantic models, regenerate, commit with a message starting `contract:`, and tell the team before relying on the change.

### 4.0 Conventions
| Topic | Decision |
|---|---|
| URL prefix | Every backend route is under `/api`. Caddy sends `/api/*` to FastAPI and everything else to the frontend build. One origin, so no CORS in production |
| Dev setup | FastAPI on `:8000`, Vite on `:5173` with `/api` proxied to `:8000`, Postgres on `:5432` |
| JSON casing | snake_case everywhere on the wire, frontend included. No camelCase conversion |
| IDs | UUID strings for DB rows. Canvas element ids are described in 4.2 |
| Page numbers | **1-based** everywhere (API, prompts, UI). PyMuPDF is 0-based; convert at ingestion only |
| Errors | Non-2xx → `{"error": {"code": "not_found", "message": "..."}}` |
| Single user | No auth. One canvas scene and one running conversation per document |
| Turn lock | **One turn at a time per document** (an `asyncio.Lock` per doc). If a turn is running, a proactive event that would start a turn is dropped and logged as a `decision` (`chosen: "dropped_busy"`); a `chat` or `offer_accepted` is queued and runs after the current turn. Otherwise tool_use/tool_result pairs in `messages` interleave and the API rejects the next call |
| Process | **Uvicorn runs with `--workers 1`.** SSE streams, turn locks and offer state live in process memory; a second worker would receive `/api/chat` for a stream it doesn't hold |
| Image history | **History is append-only: never edit, replace or delete a past message**, images included. Claude Opus 5.5 checks that earlier turns are byte-identical, and an edited history can make the next call fail with a 400. Old viewport images stay in the history; prompt caching (one `cache_control` breakpoint on the last message) makes replaying them cheap (cache reads are 1/20 of the input price), and one image at ≤ 1568 px is roughly 2k tokens. If a conversation grows past ~150k tokens, use **simple compaction**: summarize the conversation into one message, start a new history with that summary + the new turn, and replay nothing else. Server-side compaction or context editing are also allowed, because they don't count as edits |
| Env vars | `ANTHROPIC_API_KEY`, `JEV_API_KEY`, `DATABASE_URL`, `DATA_DIR`, `MODEL` (default `claude-opus-5-5`) |

### 4.1 Coordinates (the most important rule)
- **1 canvas unit = 1 PDF point** (1/72 inch). An A4 page is 595 × 842 units.
- Origin at the top-left, **y grows downward** (same as PyMuPDF, so no flipping).
- Pages are stacked vertically at `x = 0` with a 60-unit gap: `canvas_y(1) = 0`, `canvas_y(n+1) = canvas_y(n) + height(n) + 60`.
- **The backend computes the layout at upload** and stores `canvas_x` and `canvas_y` per page. The frontend places pages where the API says.
- **Every coordinate on the wire is an absolute canvas coordinate.** The backend converts word boxes before sending (`canvas_x + x0`, `canvas_y + y0`, …). The frontend never does PDF math.
- `Rect = {x, y, width, height}` (top-left + size). `Point = {x, y}`.
- **Margin lane:** AI notes for page n go in the column `x ∈ [width + 40, width + 440]` within the page's vertical range. B's placement helper avoids existing elements using `elements_summary`.
- Page images are rendered at 2× (144 DPI) and **shown at 1× size**.

### 4.2 Canvas elements, ids and colors
| Kind | Element `id` | `customData` |
|---|---|---|
| PDF page | `page-{doc_id}-{n}` (image, `locked: true`, `fileId` = same id) | `{"kind": "pdf_page", "page": n}` |
| AI element | `ai-{8 hex}` **generated by the backend** | `{"author": "ai", "command_id": "..."}` |
| User element | Excalidraw default | none, or `{"author": "user"}` |

- Every drawing command carries the ids of the elements it creates. The agent uses them to erase or move its own drawings later, and I5 counts them.
- Page images are not stored in the scene. On load, the frontend fetches `image_url` and converts it to a dataURL.
- **Color names on the wire, hex chosen by A:** `ink`, `red`, `orange`, `blue`, `green`, `purple`, and highlights `hl_yellow`, `hl_green`, `hl_pink`.
- **Severity → style is A's decision:** `mistake` = red, `unverified` = orange + "unverified" label, `note` = blue.

### 4.3 HTTP endpoints
```
GET  /api/health                              -> {"ok": true}

POST /api/auth/signup        AuthRequest   -> 201 User + session cookie            (C)
POST /api/auth/login         AuthRequest   -> User + session cookie                (C)
POST /api/auth/logout                      -> 204, cookie cleared                  (C)
GET  /api/auth/me                          -> User | 401                           (C)

POST /api/documents          multipart file=<pdf>   -> Document          (C)
GET  /api/documents                                 -> DocumentSummary[] (C)
GET  /api/documents/{doc_id}                        -> Document          (C)
GET  /api/documents/{doc_id}/pages/{n}.png          -> image/png         (C)
GET  /api/documents/{doc_id}/scene                  -> Scene             (C)
PUT  /api/documents/{doc_id}/scene     Scene        -> {"updated_at"}    (C)

GET  /api/stream?doc_id=...        long-lived SSE, all backend → client messages (4.5)  (B)
POST /api/chat                     ChatRequest   -> 202 {"turn_id"}                    (B)
POST /api/events                   MetisEvent    -> 202 {"accepted": true}             (B)

POST /api/quizzes/{quiz_id}/answers  QuizAnswers -> QuizResult                        (B)
GET  /api/documents/{doc_id}/learner-model       -> LearnerModel                       (B)
GET  /api/documents/{doc_id}/decisions           -> DecisionLogEntry[]                 (B)
```
- **Accounts (C):** every route except `health`, `eval` and `auth/*` needs the `metis_session` cookie (HttpOnly, Secure, SameSite=Lax, 7 days) and answers 401 without it. Every `doc_id` (path, query or body) must belong to the caller, otherwise 404: a foreign document looks like a missing one. Cross-site POST/PUT/DELETE (by `Origin` / `Sec-Fetch-Site`) get 403.
- **One stream per open document.** The frontend opens `GET /api/stream` with `EventSource` when a document opens and keeps it open. Chat replies and proactive turns arrive on it. A cannot open a stream with a POST, which is why chat returns 202 rather than streaming its own reply.
- **Scene saves:** the frontend PUTs the scene with a debounce (~2 s) **and flushes a save before sending `chat` or `handwriting_block_done`**, so the agent sees the current canvas.
- **Quiz answers** are graded synchronously by the answers endpoint. The backend then feeds the result to the trigger gate itself, so the client does not send a separate `quiz_answered` event.

### 4.4 Client → backend
```ts
type ElementSummary = { id: string; type: string; author: "ai" | "user"; bbox: Rect; text?: string };

type EventContext = {
  doc_id: string;
  visible_pages: number[];
  viewport: Rect;                     // canvas units of what's on screen
  selected_element_ids: string[];
  elements_summary: ElementSummary[]; // elements in or near the viewport; no page images; freedraw as bbox only
  viewport_png?: string;              // base64 PNG, no data: prefix, long side <= 1568 px
};

type ChatRequest = EventContext & { message: string; ask_at?: Point };   // viewport_png required; ask_at = where the user opened the ask box, so drawings go near it

type MetisEvent = EventContext & (
  | { type: "page_dwell"; page: number; seconds: number }
  | { type: "handwriting_block_done"; element_ids: string[]; bbox: Rect; page?: number }  // viewport_png required
  | { type: "offer_accepted"; offer_id: string }   // starts a Tutor turn with the offer's planned help_kind
  | { type: "offer_dismissed"; offer_id: string }
);
```
`viewport_png` is sent only with `chat` and `handwriting_block_done`. Other events are small and frequent.

**Offer state** (planned `help_kind` per `offer_id`, I4 cooldown timers and dismiss backoff) is kept in process memory per document, not in the DB. It is lost on restart, which is acceptable.

### 4.5 Backend → client stream (SSE on `/api/stream`)
Each message is `event: <name>` + `data: <json>`. Everything belonging to a turn carries its `turn_id`. The frontend queues `ui` commands and **plays them in order**; with `animate: true` (default), elements appear one after another (~150–400 ms each, arrows drawn progressively).

| `event` | `data` | Frontend does |
|---|---|---|
| `turn_start` | `{turn_id, cause: "chat" \| "proactive" \| "offer" \| "quiz", goal?}` | Opens a new assistant message and disables input |
| `text_delta` | `{turn_id, text}` | Appends text. `[[p:12]]` renders as a chip that pans to page 12 |
| `tool_status` | `{turn_id, tool, status: "started" \| "done" \| "error", label}` | Shows a small status line |
| `ui` | `{turn_id, command: UICommand}` | Queues and plays the command |
| `decision` | `{entry: DecisionLogEntry}` | Appends to the decision log panel (may arrive with no turn, e.g. `stay_silent`) |
| `done` | `{turn_id}` | Closes the message and re-enables input |
| `error` | `{turn_id?, message}` | Shows the error and re-enables input |
| `ping` | `{}` | Every 15 s, keeps proxies from closing the stream. Ignore |

```ts
type Color = "ink" | "red" | "orange" | "blue" | "green" | "purple";
type HighlightColor = "hl_yellow" | "hl_green" | "hl_pink";

type UICommand = { command_id: string; animate?: boolean } & (
  | { cmd: "highlight"; ids: string[]; rects: Rect[]; color?: HighlightColor }   // one rect per text line; ids[i] ↔ rects[i]
  | { cmd: "annotate"; kind: "circle" | "underline" | "box"; target: Rect;
      severity: "mistake" | "unverified" | "note";
      mark_id: string;
      note?: { id: string; text: string; at: Point };   // at = top-left, placed in the margin lane by B
      arrow_id?: string }                               // present → A draws an arrow from the note to the target
  | { cmd: "write_text"; id: string; text: string; at: Point; size?: "s" | "m" | "l"; color?: Color }
  | { cmd: "draw_diagram"; id: string; mermaid: string; at: Point }   // stretch 1
  | { cmd: "pan_to"; rect: Rect }                                      // B resolves page/anchor → rect
  | { cmd: "erase"; ids: string[] }                                    // AI elements only
  | { cmd: "offer"; offer_id: string; id: string; text: string; at: Point }   // hand-drawn margin note with accept/dismiss
  | { cmd: "quiz"; quiz: Quiz }                                        // rendered as a card in the chat panel
);
```
- Text sizes: `s` = 16, `m` = 20 (default), `l` = 28.
- **Annotate notes** are drawn at size `s` (16) in the handwriting font (Excalifont), **verbatim**: the backend wraps them with `\n` and the frontend never re-wraps. Metrics for wrapping and placement: character width ≤ 0.6 × font size (measured: Turkish prose ≈ 0.48, digits and math ≈ 0.6, so 0.6 is a safe bound), line height 1.25 × font size. At 16 that is ≤ 41 characters per line in the 400-unit margin lane.
- **Math:** answer text (`text_delta`) may use LaTeX (`$...$` inline, `$$...$$` display); the frontend renders it with KaTeX. Canvas text (`annotate` notes, `write_text`, `offer`) cannot render LaTeX: use plain Unicode there (λ, x², −, ≠, √).
- **`pan_to`** fits the whole rect on screen (zooms as needed), so it can include the margin lane.
- **`elements_summary`** contains user elements in or near the viewport plus **every** AI element in the document (with `author: "ai"`), so the backend can erase its own drawings and avoid overlapping off-screen notes.
- **Tool status labels** (`tool_status.label`) are user-facing: write them in Turkish.
- Applied AI elements become part of the scene and are saved by the normal debounced PUT. **The backend never writes the scene.**
- The server validates every command before streaming it: schema, coordinates inside the document's canvas extents (+ a margin), and the I5 element budget.

**Example turn** (A builds the client-side mock from this):
```
event: turn_start
data: {"turn_id":"t1","cause":"chat"}

event: tool_status
data: {"turn_id":"t1","tool":"search_document","status":"done","label":"Found 'eigenvalue' on p.12"}

event: ui
data: {"turn_id":"t1","command":{"command_id":"c1","cmd":"pan_to","rect":{"x":0,"y":10200,"width":1000,"height":842}}}

event: ui
data: {"turn_id":"t1","command":{"command_id":"c2","cmd":"highlight","ids":["ai-1a2b3c4d"],"rects":[{"x":72,"y":10410,"width":180,"height":14}],"color":"hl_yellow"}}

event: ui
data: {"turn_id":"t1","command":{"command_id":"c3","cmd":"annotate","kind":"circle","target":{"x":66,"y":10404,"width":192,"height":26},"severity":"note","mark_id":"ai-5e6f7a8b","note":{"id":"ai-9c0d1e2f","text":"λ: how much the\nvector stretches","at":{"x":640,"y":10380}},"arrow_id":"ai-3a4b5c6d"}}

event: text_delta
data: {"turn_id":"t1","text":"An eigenvalue tells you how much a vector is stretched [[p:12]]."}

event: done
data: {"turn_id":"t1"}
```

### 4.6 Quiz
```ts
type Quiz = { quiz_id: string; questions: {
  question_id: string; kind: "multiple_choice" | "short_answer";
  prompt: string; choices?: string[]; page_refs: number[] }[] };

type QuizAnswers = { answers: { question_id: string; answer: string }[] };
type QuizResult  = { results: { question_id: string; attempt_id: string; correct: boolean;
                                feedback: string; page_refs: number[] }[] };
```
The answer key stays server-side. Each graded answer becomes an `evidence` row (I3).

**Topics are created at quiz generation (B):** the quiz tool assigns a topic name to each question and calls `upsert_topic`. No extra LLM call at ingest. Check-my-work and diagnostic evidence reuse an existing topic or upsert one the same way.

### 4.6.1 Learner model API (C provides in `app/learner/`, B calls)
```python
upsert_topic(document_id, name, page_refs) -> topic_id
record_evidence(topic_id, kind: Literal["quiz", "check", "diagnostic"], ref_id, correct: bool, note: str | None) -> evidence_id
update_mastery(topic_id, correct: bool) -> float          # BKT step, returns new p_mastery
record_hypotheses(topic_id, hypotheses: list[{text, prob}], evidence_ids) -> list[hypothesis_id]
learner_summary(document_id) -> LearnerModel
```
B never writes the learner-model tables with direct SQL. Until C delivers, B uses an in-memory stub with the same signatures.

### 4.7 Tool interface
```python
class Tool(Protocol):
    name: str
    input_model: type[BaseModel]          # → JSON schema for the model
    async def run(self, args, ctx: TurnCtx) -> ToolResult: ...
# ToolResult = {model_text: str, ui_commands: list[UICommand], evidence_ref: str | None}
```
The loop only sees `Tool`. Invariants I1, I3, I4 and I5 are **decorators wrapped around tools**, so tools stay rule-free and every rule lives in `agent/invariants.py`. The Verifier (owned by C) is called only through its API (4.8). If an anchor text isn't found, the tool returns an error to the model so it can retry; it never guesses coordinates.

### 4.8 Verifier API
```python
verify_steps(lines: list[str], kind: Literal["expr", "equation"], problem: str | None = None) -> {
  "transitions": [{"i": int, "status": "equivalent" | "implication_only" | "not_equivalent" | "unparsed",
                   "method": "symbolic" | "numeric" | None}],     # method is None when unparsed
  "first_error_line": int | None }
```
- **Line numbers are 1-based everywhere.** `i` is the line a step **arrives at**: `i = k ≥ 2` is line k-1 → line k, and the red mark goes on line `i`. `first_error_line` is the first `i` with `not_equivalent`.
- **`problem`** (optional): the exercise text, which B takes from the page. When given, `i = 1` checks problem → line 1, so a wrongly copied problem is caught. Without it, line 1 is not checked. (The planned demo mistake is still after line 1.)
- **Unparsed line k:** the step into k is `unparsed`. Line k+1 is compared with the last line that parsed: that step may be `equivalent` or `implication_only`, but never `not_equivalent` (a wrong result there becomes `unparsed`), so a skipped line can never cause a red mark.
- **After an error**, later lines are compared with the erroneous line, so only the line that made the mistake is red.
- Plain-text math, parsed with SymPy using implicit multiplication and `^` as power.
- `parse_expr` uses `eval` internally, so input is character-whitelisted and the verifier runs in a separate process with a 3 s timeout, a memory cap and no network.
- Equations compare solution sets, so squaring both sides gives `implication_only` (a warning, not an error). Expressions fall back to 10-point numeric checks when `simplify` fails.

**Line positions for check-my-work (B, deterministic):** the backend groups the freedraw elements of `handwriting_block_done` into lines by clustering their bboxes on the y axis and numbers them 1..n top to bottom. The vision prompt asks for a transcription of lines 1..n, so line i's rect is already known and `annotate` targets it directly. No bboxes from the VLM.

**Correcting "I read: …":** done in chat, no separate UI (e.g. "line 3 is x^2 - 4"). The Tutor applies the correction and reruns the Verifier.

### 4.9 Database (Postgres)
```
users         (id, email unique lower-case, password_hash argon2id, created_at)                -- C
sessions      (id = sha256(cookie token), user_id, created_at, expires_at)                    -- C
documents     (id, title, filename, page_count, created_at, owner_id → users)                 -- C
pages         (document_id, n, width, height, canvas_x, canvas_y, text,
               words jsonb  -- [[x0,y0,x1,y1,"word",block,line,word_no], ...] page coords
               tsv tsvector, pk(document_id, n))                                              -- C
scenes        (document_id pk, elements jsonb, updated_at)                                    -- C
turns         (id, document_id, cause, created_at)                                            -- B
messages      (id, document_id, seq, role, content jsonb, created_at)  -- append-only (Opus 5.5)  -- B
quizzes       (id, document_id, questions jsonb, answer_key jsonb, created_at)                -- B
quiz_attempts (id, quiz_id, question_id, answer, correct, feedback, created_at)               -- B
topics        (id, document_id, name, page_refs int[])                                        -- C
mastery       (topic_id, p_mastery float, n_obs int, updated_at)                              -- C
evidence      (id, topic_id, kind[quiz|check|diagnostic], ref_id, correct bool, note, created_at)  -- C
hypotheses    (id, topic_id, text, prob float, status[open|confirmed|rejected], evidence_ids text[])  -- C
decision_log  (id, ts, document_id, trigger, payload jsonb)                                   -- B
checks        (id, document_id, page, line_rects jsonb, transcription jsonb, line_status jsonb,
               problem, created_at)  -- check-my-work results, read by I1 after a restart         -- B
```
The mastery update is BKT with fixed parameters: deterministic and explainable in one sentence. Files: `{DATA_DIR}/{doc_id}/source.pdf` and `{DATA_DIR}/{doc_id}/pages/{n}.png`.

### 4.10 Repo layout (ownership avoids merge conflicts)
```
frontend/                      A   (Vite + React + TS + Excalidraw)
  src/contracts.ts             generated, never edited by hand
backend/
  app/main.py, config.py, db.py   shared; small edits only
  app/contracts/               B   (source of truth)
  app/agent/                   B   loop, invariants, trigger gate, decision log
  app/tools/                   B
  app/api/                     B: stream, chat, events, quizzes · C: documents, scene
  app/ingest/                  C   PDF → pages, PNGs, word boxes
  app/verifier/                C
  app/learner/                 C   topics, mastery, evidence, hypotheses
  eval/                        C
deploy/Caddyfile               C
docker-compose.yml, .env.example
```
Only B edits `app/contracts/`.

### 4.11 Who mocks what
- **A** builds against a client-side mock stream (the 4.5 example) and a fixture `Document`, so A is never blocked.
- **B** tests the agent with `curl -N /api/stream` in one terminal and `curl -X POST /api/chat` in another. No UI needed.
- **C** delivers upload + `GET /api/documents/{id}` + page PNGs first, since A and B both depend on them.

**First integration check:** upload a PDF → pages appear on the canvas → a hardcoded `highlight` on p.1 lands exactly on the right word. If that works, the coordinate contract works.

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
Postgres: documents, pages, scenes, quiz_attempts, topics, mastery, evidence, hypotheses, decision_log
Files: PDFs + page PNGs (Docker volume)
```
**Why our own loop on the Messages API:** tools act on live UI state, latency matters, and we need the invariant layer between the model and the effectors. A framework would put that layer out of reach.

**Deploy:** Docker Compose (Caddy serving the frontend build + reverse proxy with automatic HTTPS, FastAPI, Postgres) on `groupX.gdgoncampusyu.com`. HTTP is enough for the hackathon, so the Caddyfile keeps an `http://` site block as a fallback: a certificate problem must never take the demo down. Secrets in a gitignored `.env`. **Hello world deployed within the first hour.**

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
- Upload: PDF MIME + magic-byte check, ≤ 20 MB, ≤ 50 pages, rendered in a worker with a timeout.
- Rate limit per IP on `/chat` and `/events` (slowapi or Caddy).
- Command validation (4.5) and invariants I5–I6.
- Verifier sandbox (4.8).
- Single origin, so no CORS middleware (4.0); HTTPS via Caddy with an HTTP fallback (Section 6); Postgres not exposed outside the Compose network.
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
| 14–16 | Apply commands + animation, highlight, pan_to, event emitter | `annotate` with I1 wired to the Verifier API, trigger gate (Jev + fallback), diagnose tools, decision log | **Verifier service** (4.8), security list, rate limits |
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
| Large PDFs slow the canvas | Render at 2x, shown at 1x; cap at 50 pages |
| AI drawings overlap the page | Margin-placement helper: free column to the right of the page |
| LLM latency | Stream text first, animate drawings as tool calls arrive; the trigger gate keeps proactive decisions sub-second |
| Vision misreads handwriting → Verifier checks the wrong thing | Show "I read: …" and let the user correct; unparsed → orange, never red |
| Jev is new and external (API access, key, unknown failure modes) | Make one real Jev call before building on it; build the rule fallback first (it is also the cut plan); 1.5 s timeout → rule fallback; self-explanatory option names; trigger-gate eval suite |
| Proactive offers feel annoying | I4 cooldowns, backoff on dismiss, `stay_silent` as the default |
| Non-deterministic agent in a live demo | Invariants bound behaviour; rehearse twice on the live URL; backup video |