# Metis: Scope (locked before coding)

**One line:** A study canvas where your PDF, your handwriting and an AI tutor share the same infinite whiteboard. The AI sees what you see, highlights the book, draws and writes by hand next to your notes, checks your handwritten work and tracks your weak spots.

**Pitch contrast:** Computer-use agents (OpenAI Skydive and similar) have to *look at your screen*. Metis already *knows* what's on it: page text with word positions, your strokes as structured data and a rendered image of your view.

---

## 1. Core concept: one canvas

- An infinite, pannable and zoomable canvas (Excalidraw, MIT license).
- PDF pages are placed on the canvas as **locked background images**, stacked vertically.
- The user and the AI draw on the **same layer**: on the pages, in the margins, anywhere around them.
- Everything on the canvas is JSON (Excalidraw elements), so the AI can read, place, move and group things.
- Sketchy hand-drawn shapes and a handwriting font for text are built in, so AI output looks hand-drawn.

### How the AI "sees"
| Input | Source |
|---|---|
| Page text + word bounding boxes | PyMuPDF on upload, stored in the DB |
| What's on screen (handwriting, drawings, page) | Client exports the current viewport to PNG and sends it to the vision model |
| Canvas structure | Element JSON (simplified: id, type, position, size, text) |
| Context | Current page(s) in view, selected elements, recent quiz results |

### How the AI "draws"
- The AI calls tools with **page-relative or canvas coordinates**, or **anchor text** ("circle the word *eigenvalue* on p.12"). The backend resolves anchor text to a bounding box using PyMuPDF word positions.
- The frontend receives draw commands as a stream and adds elements **one at a time with a stroke animation**, so it looks like the AI is drawing live.
- Diagrams: the AI writes Mermaid, and `@excalidraw/mermaid-to-excalidraw` turns it into hand-drawn shapes placed beside the relevant page.

---

## 2. Must-have features (the demo depends on these)

1. **PDF upload → canvas.** Pages rendered to images (PyMuPDF), placed on the canvas, text and word boxes stored.
2. **Agent chat panel** (text). The agent sees the viewport image, page text and canvas JSON.
3. **Highlight and jump.** Answers cite pages. The agent pans the canvas to the passage and highlights it (a translucent rectangle over the word boxes).
4. **AI annotations on the PDF.** Circle or underline a term, then an arrow to a handwritten margin note.
5. **AI diagrams.** Concept maps and flowcharts via Mermaid → hand-drawn, placed beside the page.
6. **Handwriting.** The user writes with the pen tool, and notes save to the DB.
7. **Check my work.** The user solves a problem by hand. The AI reads it from the viewport image, circles the mistake in red and writes the correction next to it.
8. **Quiz and weak spots.** Generates problems from the pages being studied, grades answers, logs weak topics with page references, and answers "what should I study?" with jump links.
9. **Deployed live** on the VM, with a DB, README and architecture diagram.

## 3. Stretch (in order)
1. Rearrange or tidy notes on command ("group my notes by topic").
2. Proactive tutor: a fast trigger (Jev or a cheap model) watches time on page and quiz errors, and decides *when* to offer help.
3. Voice input/output (browser Web Speech API).
4. Freehand AI sketches (arbitrary pictures, not just shapes).

## 4. Cut
Accounts (single default user), PPTX (export slides to PDF), multi-user and collaboration, mobile layout, LaTeX typesetting on canvas (math is plain text like `x² + 3x`).

---

## 5. Architecture

```
React (Vite + TS) + Excalidraw
 ├─ Canvas: PDF page images (locked) + user/AI elements
 ├─ Chat panel
 └─ POST /chat {doc_id, viewport_png, visible_pages, selection, elements_summary, message}
        │   SSE stream: text deltas + UI commands (draw, highlight, pan_to)
        ▼
FastAPI (Python)
 ├─ Agent loop: Anthropic Messages API, Claude Opus 5.5, our own tool loop
 ├─ Read tools:   search_document, get_page_text, get_weak_topics
 ├─ Canvas tools: highlight, annotate (circle/underline + margin note + arrow),
 │                write_text, draw_shapes, draw_diagram (mermaid), pan_to
 ├─ Study tools:  create_quiz, grade_answer, log_weak_topic
 └─ Canvas tools return "ok" to the model; the command is streamed to the client and saved
        ▼
Postgres: documents, pages (text + word boxes), canvas_scene (JSON), quiz_attempts, weak_topics
Files: uploaded PDFs + rendered page PNGs (Docker volume)
```

**Why our own loop on the Messages API (not Managed Agents):** the tools act on live UI state and need low latency, and there is no sandbox or file work for the agent to do.

**Deploy:** Docker Compose (frontend build served by Caddy/Nginx, FastAPI, Postgres) on `groupX.gdgoncampusyu.com`. Secrets in `.env`, which is gitignored. **First deploy of a "hello world" within the first hour.**

---

## 6. Team split

| Time | A: Canvas / frontend | B: Agent / backend | C: Data / infra / pitch |
|---|---|---|---|
| 11–12 | Vite + React + Excalidraw, pan/draw | FastAPI + Claude call + tool loop skeleton | VM, Docker Compose, Postgres, deploy |
| 12–14 | PDF pages on canvas, save/load scene | SSE streaming, canvas tool schemas | Upload → PyMuPDF render + word boxes |
| 14–16 | Apply draw commands + animation, highlight, pan_to | anchor-text → coords, annotate/diagram tools | Quiz/grade/weak-topics tables + tools |
| 16–17:30 | Chat panel polish, "check my work" flow | Prompt tuning, viewport-image context | README, architecture diagram, demo PDF |
| 17:30–18:30 | Stretch items only if must-haves are solid | | Rehearse the demo on the live URL |
| **18:30** | **Feature freeze.** Fixes only. | | |

## 7. Demo script (5 min)
1. Open a lecture PDF and ask **"explain this derivation."** The canvas pans to the page, lines get highlighted, a key term is circled with a handwritten margin note, and a concept diagram draws itself beside the page.
2. Solve a problem by hand next to the page and ask **"check my work."** The AI circles the mistake in red and writes the fix.
3. **"Quiz me"**, answer, then **"what should I study?"** Weak topics with links that jump to the right pages.

## 8. Risks
| Risk | Mitigation |
|---|---|
| Coordinate mapping (PDF points → canvas) is off | One shared conversion function, tested on day one with a single highlight |
| Large PDFs slow the canvas | Render at ~1.5x, cap at ~40 pages for the demo |
| AI drawings overlap the page | Margin-placement helper: put notes in a free column to the right of the page |
| LLM latency feels slow | Stream text immediately, then animate drawings as tool calls arrive |
