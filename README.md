# Voice Browser Agent

**Browse the web. Just by speaking.**

[![CI](https://github.com/safaltasaxena/extension/actions/workflows/ci.yml/badge.svg)](https://github.com/safaltasaxena/extension/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Live Website:** [extension-7g6.pages.dev](https://extension-7g6.pages.dev) · **Direct Download:** [Chrome Extension ZIP](https://extension-7g6.pages.dev/downloads/voice-browser-agent-extension.zip) · **Hosted API:** `https://extension-u1zs.onrender.com`

---

**Voice Browser Agent** is a general-purpose, voice-first Chrome Manifest V3 extension that observes live webpages, navigates across sites, fills forms, summarizes structured content, and pauses for explicit human approval before consequential actions.

It is built for accessibility-first users, knowledge workers, and developers who want hands-free or conversational browser operation across unfamiliar websites—with **no local backend setup or personal API keys required**.

---

## Quick Start (Local Docker Evaluation)

Run the entire evaluation environment with one command—**no `.env` file, Groq API key, or Supabase credentials required**:

```bash
docker compose up --build
```

Open **`http://localhost:3000`** in your browser.

- **Works offline (`MOCK_LLM=1`, simulated responses):** Evaluation interface, simulated conversational replies, deterministic memory commands (`"Remember that my preferred country is India."`, `"What is my preferred country?"`), conversation history CRUD, and keyboard/high-contrast accessibility controls.
- **Requires live credentials:** Real Groq LLM reasoning (`GROQ_API_KEY`) and multi-user Supabase authentication/RLS (`SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`).
- **Requires the Chrome MV3 extension:** Live DOM inspection, clicking, form filling, and approval gates on external browser tabs. Download the production extension ZIP directly from the banner or [extension-7g6.pages.dev](https://extension-7g6.pages.dev/downloads/voice-browser-agent-extension.zip).

---

## What Makes This Different

### Voice-First Browser Interaction
Users can operate and query websites using natural spoken commands via **Wispr Flow** (OS-level speech dictation directly into the focused side-panel command input) alongside standard keyboard entry (`Enter` to send, `Shift+Enter` for newline, `Ctrl+Enter` also supported). *Wispr Flow provides input-field dictation rather than a custom streaming audio SDK.*

### General-Purpose Browser Automation
Instead of relying on hardcoded CRM workflows or site-specific selectors, the agent dynamically extracts live DOM observations, assigns numeric `ref` handles, and discovers interactive controls beyond the initial fold using the same reusable browser tools across supported websites. *(Compatibility varies across complex sites; CAPTCHAs, closed cross-origin iframes, and native OS dialogs are not automated.)*

### Webpage Intelligence
The extension acts as both a browser operator and a contextual page assistant: users can ask questions about the active tab, inspect heading hierarchies (`h1`–`h4`), locate deep footer/menu links, and receive structured markdown summaries, lists, or tables grounded in observed page text.

### Persistent Personalization
Explicitly authorized preferences (such as a preferred country) persist across conversations, extension reloads, and backend restarts, and can be applied during form filling. Users can inspect, edit, disable, or delete saved memories at any time, and recall verified outcomes from previous sessions.

### Interruptible, Human-Controlled Execution
Tasks are never fire-and-forget. Users can pause, resume, cancel, send mid-task corrections without discarding unrelated context, answer clarification prompts, and approve or reject consequential actions (such as form submissions) before execution.

### Verified Execution & Transparency
Every action passes through `observationId` staleness checks and post-action DOM/URL verification (`value`, `checked`/`unchecked`, `effect.verdict`), backed by HMAC-attested action receipts and an optional live **Agent** + **Diagnostic** view rather than trusting unverified LLM claims.

### Accessibility & Privacy
Keyboard navigation, `Escape`-dismissible modals, ARIA status announcements, `prefers-reduced-motion` support, and a persisted high-contrast theme pair with Supabase Auth, PostgreSQL Row-Level Security (RLS), user-scoped WebSockets, and explicit memory consent.

---

## Architecture

```mermaid
flowchart LR
    User[User / Wispr Flow Dictation] --> SP[Chrome Side Panel\nReact + Vite]
    SP <-->|chrome.runtime| SW[MV3 Service Worker]
    SW <-->|chrome.tabs| CS[Content Scripts\nobservation-engine / action-dispatch]
    CS <--> DOM[Active Webpage DOM]
    SW <-->|WSS /ws + AUTH| API[FastAPI Backend\nRender]
    SP -->|HTTPS REST + Bearer JWT| API
    API --> Orch[Agent Orchestrator\nGuards + Verification]
    Orch --> LLM[Groq ToolCallingProvider\nqwen/qwen3.8-27b]
    API <-->|User JWT + RLS| DB[(Supabase\nAuth + PostgreSQL)]
    CF[Cloudflare Pages\nextension-7g6.pages.dev] -->|ZIP & Auth Confirm| User
```

---

## Comprehensive Feature Inventory

### Browser Automation & Registered Tools

The backend registers **16 native tools** in [`tools.py`](voice-browser-agent/backend/app/agent/tools.py): **12 browser action tools** dispatched to the extension content scripts, and **4 internal agent-control tools** (`ask_user`, `request_approval`, `done`, `expand_tools`).

| Category | Tool Name(s) | Behavior |
|---|---|---|
| **Interaction** | `click`, `type_text`, `select_option`, `check_element`, `uncheck_element`, `press_key` | Click links/buttons, fill inputs/contenteditables, select dropdowns, toggle checkboxes/radios, and send keyboard keys by `ref` |
| **Navigation** | `navigate`, `go_back`, `scroll_page` | Open observed URLs (blocking `javascript:`/`data:`/`vbscript:`), step back in history, and scroll (`up`/`down`/`left`/`right`) |
| **Discovery & Reading** | `find_elements`, `get_links`, `read_page` | Search live DOM beyond the 400-element cap, filter links, and extract heading-organized (`h1`–`h4`) page sections |
| **Agent Control (Internal)** | `ask_user`, `request_approval`, `done`, `expand_tools` | Request clarification (never asking for `ref`s), gate consequential actions, emit structured completions, or unlock all tools |

All browser actions execute as a bounded multi-turn loop with parallel form-field batching (`temperature=0.0`) and post-action verification (`action-dispatch.js`).

### Webpage Understanding
- Contextual Q&A grounded in live visible text (`compactTextLimit=3000`) and heading structures.
- Structured markdown answers (`summary`, `list`, `table`, `direct_answer`, `action_confirmation`, `clarification`, `partial`, `error`) rendered in pure JSX with zero `dangerouslySetInnerHTML`.
- On-demand `discoverInteractiveElements()` scanning past `MAX_INTERACTIVE=400` and registering valid `ref`s for deep links/buttons.

### Voice & Text Interaction
- **Wispr Flow** dictation into the side-panel command input (never auto-submitted on raw input events).
- **Enter** to send, **Shift+Enter** for multiline input, **Ctrl+Enter** / **Cmd+Enter** also supported, and IME `isComposing` protection.
- In-flight clarification replies and mid-task natural-language corrections routed to the active task.

### Live Execution Controls
- **Pause**, **Resume**, **Stop / Cancel**, and inline **Correction** input in `AgentPanel`.
- Version-bound **Approve / Reject** cards for consequential actions (`waiting_for_approval`).
- Distinct task and connection states: `created`, `running`, `waiting_for_input`, `waiting_for_approval`, `paused`, `completed`, `failed`, `cancelled`, plus `Backend connected`, `Server waking up — retrying…`, `Authentication required — please sign in.`, and `Backend disconnected — retrying…`.

### Semantic Memory, Episodic Memory & Browser History
- **Semantic Memory (`user_memories`):** Explicitly saved user preferences (`"Remember that..."`, `"Actually, remember X instead"`, `"Update my..."`, `"Forget..."`, `"What is my..."`, `"What do you remember?"`), persisted in Supabase across conversations, extension reloads, and backend restarts, and applied when relevant during form tasks. Users can view, edit, delete, clear all, or disable memory in Settings.
- **Episodic Memory (`tasks` + `action_receipts`):** Recalls verified outcomes of previous tasks (`"Did you successfully submit that form yesterday?"`) using backend-attested action receipts rather than unverified chat claims.
- **Browser History Navigation:** `go_back` navigates the active tab's browser history stack (distinct from persistent conversation/task memory).

### Conversation Management
- Persistent conversation list (`HistoryDrawer`), **+ New** conversation, switching, inline renaming, deletion (cascading messages/tasks), and automatic restoration across extension reloads.
- Asynchronous responses bind strictly to their originating `conversation_id`, and duplicate reconnect writes are prevented.

### Transparency & Diagnostics
- **Show/Hide Agent** toggles live step progress, status badges, and approval controls.
- **Show/Hide Diag** toggles the developer `DiagnosticPanel` (`observe`, `click`, `fill`, `select`, `check`, `uncheck`, `scroll`, `press_key`, `navigate`, `switch_tab`, `wait_for_state`, `extract`) to inspect `observationId`s, interactive `ref`s, and manual action execution/verification results.
- Distinguishes `executed`/`verified` outcomes from `failed`, `partial`, `cancelled`, and `unknown` outcomes.

### Accessibility
- Voice + keyboard operation, logical tab order, visible `:focus-visible` outlines, `Escape`-dismissible modals, `<label htmlFor>` associations, `role="status"` / `role="dialog"` / `aria-modal`, `prefers-reduced-motion` support, and persisted **High contrast mode**.
- Automated `axe-core` tests pass with 0 critical/serious violations in `jsdom` *(computed CSS color-contrast and full screen-reader compliance are not claimed from `jsdom` alone; see [ACCESSIBILITY.md](docs/ACCESSIBILITY.md))*.

### Security & Privacy
- **Supabase Auth + RLS:** Email/password auth stored in `chrome.storage.local` (isolated from webpage scripts), backend JWT verification, and PostgreSQL Row-Level Security isolating every user's conversations, tasks, receipts, memories, and settings.
- **WebSocket & Origin Security:** Initial `AUTH` frame handshake (`4401` rejection), `UserScopedConnectionManager` preventing cross-user broadcasts, CORS/WS origin validation, per-user `UserRateLimiter`, `1 MB` HTTP / `256 KB` WS payload caps, and `ENV=production` startup guards.
- **Prompt Injection & Data Hygiene:** Untrusted webpage framing, `contains_false_memory_claim()` blocking webpage-induced memory claims, strict write provenance, password masking, URL secret-param stripping, HMAC-SHA256 `attestation_hmac` on receipts, and `fixture-f-malicious-text.html` adversarial testing. *(These layers mitigate known attack paths but do not guarantee immunity against all malicious websites; see [SECURITY.md](docs/SECURITY.md)).*

---

## AI Engineering Under the Hood

- **Agent Orchestration (`orchestrator.py`, `task_state.py`, `guards.py`, `completion.py`):** Native Groq tool-calling loop (`qwen/qwen3.8-27b`) with `Guards` (loop/no-effect detection), `CompletionDebt` (blocking unverified completions), versioned interruption handling, and bounded retries.
- **Browser Grounding (`observation-engine.js`, `action-executors.js`, `action-dispatch.js`):** Structured DOM snapshots with `ref`-only targeting, `observationId` staleness checks, adaptive `1.5s` settle, and post-action verification.
- **Context & Inference Efficiency (`tools.py`, `dom_diff.py`, `provider.py`):** Context-aware tool subsetting (`select_tools_for_context()` with `expand_tools` fallback), line-level DOM diffs across same-URL turns, `WorkingMemory` preservation, `_ProviderRateGate` token-budget reservation (`7,000` ITPM / `200,000` TPD), and deterministic zero-LLM memory CRUD/recall. *(Latency and token usage remain constrained by free-tier provider limits.)*
- **Reliability & Safety (`ws.py`, `supabase_store.py`, `AgentPanel.jsx`):** Version-bound approvals, interrupted-task recovery on backend restart without replaying consequential actions, and strict separation of user instructions from untrusted DOM data.
- **Evaluation-Driven Engineering ([EVALUATIONS.md](docs/EVALUATIONS.md)):**

| Suite | Scope | Latest Verified Offline Result |
|---|---|---|
| **Backend (`pytest`)** | Tool calling, guards, completion debt, DOM diffing, auth, RLS isolation, memory CRUD, message persistence | **182 passed, 0 failed** (`MOCK_LLM=1`) |
| **Frontend (`vitest` + `axe-core`)** | `CommandInput` (`Enter`, `Shift+Enter`, `Ctrl+Enter`, IME), `AgentPanel` recovery, `ConnectionStatus`, `axe-core` accessibility | **25 passed, 0 failed** (4 files) |
| **Browser Regression (`test_phase2.py`)** | Forms (`a`/`b`), dynamic DOM (`c`), SPA nav (`d`), disabled/readonly, password masking, stale refs (`e`), adversarial text (`f`), scroll/key/extract, tab targeting | **10 passed, 0 failed** |
| **Offline Extension E2E** | `CP1` greeting, `CP2+11` privacy+read, `CP3` references, `CP4+6+7` form+approval, `CP5` clarification, `CP8` nav+back, `CP9+10` pause+correction, `CP12` modal+new tab, `CP-B` checkbox/radio+`>400` discovery+headings+XSS | **9 passed, 0 failed** |

  **Controlled Live Groq Benchmark (`qwen/qwen3.8-27b`, `temperature=0.0`):**
  - `socivo` (live privacy navigation): **PASS** (`5,012` in / `93` out, `2` requests, `1` action, `6.4s`)
  - `contact` (4-field parallel form batch): **PASS** (`4,144` in / `239` out, `2` requests, `4` actions, `34.0s` incl. 25s ITPM pacing)
  - `summarize` (page summarization): **PASS** (`3,431` in / `164` out, `2` requests, `1` action, `2.7s`)

*Offline deterministic tests do not prove universal live website compatibility; live benchmarks and manual production acceptance are tracked separately in [EVALUATIONS.md](docs/EVALUATIONS.md).*

- **Production Stack:** Chrome MV3 + React 18 / Vite 5 frontend, Python / FastAPI / Uvicorn on Render, Groq `qwen/qwen3.8-27b`, Supabase Auth + PostgreSQL, Cloudflare Pages static site + ZIP distribution, and GitHub Actions CI.

---

## Original Contributions vs. Open-Source Reuse

This project transparently adapts proven browser-agent primitives and pairs them with original end-to-end engineering (see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [third_party/kiki-oss-audit/](third_party/kiki-oss-audit/)):

- **Reused & Adapted (`kiki-group/kiki-oss`, MIT):** MV3 service-worker/content-bridge messaging pattern and initial DOM accessibility-tree / action-executor structure—heavily modified to remove direct browser-side LLM/audio calls, enforce `ref`-only execution, mask passwords, add `discoverInteractiveElements()`, heading-structured `read_page()`, and post-action verification.
- **Adapted Patterns (`nanobrowser/nanobrowser`, Apache-2.0):** Ported `Guards`, `CompletionDebt`, line-level `dom_diff`, `_ProviderRateGate` concepts, `waitForTabLoad`, and `since_seq` task restoration to Python/FastAPI and React.
- **Original Project Engineering:** FastAPI orchestrator & Groq native tool-calling adapter, Wispr Flow side-panel UX, Supabase Auth + PostgreSQL RLS persistence, HMAC-attested action receipts, zero-LLM semantic/episodic memory manager, false-memory-claim guard, `axe-core` accessibility suite, Render/Cloudflare deployment, and Playwright E2E harness.

---

## AI Engineering Under the Hood

- **Agent Orchestration (`orchestrator.py`, `task_state.py`, `guards.py`, `completion.py`):** Native Groq tool-calling loop (`qwen/qwen3.8-27b`) with `Guards` (loop/no-effect detection), `CompletionDebt` (blocking unverified completions), versioned interruption handling, and bounded retries.
- **Browser Grounding (`observation-engine.js`, `action-executors.js`, `action-dispatch.js`):** Structured DOM snapshots with `ref`-only targeting, `observationId` staleness checks, adaptive `1.5s` settle, and post-action verification.
- **Context & Inference Efficiency (`tools.py`, `dom_diff.py`, `provider.py`):** Context-aware tool subsetting (`select_tools_for_context()` with `expand_tools` fallback), line-level DOM diffs across same-URL turns, `WorkingMemory` preservation, `_ProviderRateGate` token-budget reservation (`7,000` ITPM / `200,000` TPD), and deterministic zero-LLM memory CRUD/recall. *(Latency and token usage remain constrained by free-tier provider limits.)*
- **Reliability & Safety (`ws.py`, `supabase_store.py`, `AgentPanel.jsx`):** Version-bound approvals, interrupted-task recovery on backend restart without replaying consequential actions, and strict separation of user instructions from untrusted DOM data.
- **Evaluation-Driven Engineering ([EVALUATIONS.md](docs/EVALUATIONS.md)):**

| Suite | Scope | Latest Verified Offline Result |
|---|---|---|
| **Backend (`pytest`)** | Tool calling, guards, completion debt, DOM diffing, auth, RLS isolation, memory CRUD, message persistence | **182 passed, 0 failed** (`MOCK_LLM=1`) |
| **Frontend (`vitest` + `axe-core`)** | `CommandInput` (`Enter`, `Shift+Enter`, `Ctrl+Enter`, IME), `AgentPanel` recovery, `ConnectionStatus`, `axe-core` accessibility | **25 passed, 0 failed** (4 files) |
| **Browser Regression (`test_phase2.py`)** | Forms (`a`/`b`), dynamic DOM (`c`), SPA nav (`d`), disabled/readonly, password masking, stale refs (`e`), adversarial text (`f`), scroll/key/extract, tab targeting | **10 passed, 0 failed** |
| **Offline Extension E2E** | `CP1` greeting, `CP2+11` privacy+read, `CP3` references, `CP4+6+7` form+approval, `CP5` clarification, `CP8` nav+back, `CP9+10` pause+correction, `CP12` modal+new tab, `CP-B` checkbox/radio+`>400` discovery+headings+XSS | **9 passed, 0 failed** |

  **Controlled Live Groq Benchmark (`qwen/qwen3.8-27b`, `temperature=0.0`):**
  - `socivo` (live privacy navigation): **PASS** (`5,012` in / `93` out, `2` requests, `1` action, `6.4s`)
  - `contact` (4-field parallel form batch): **PASS** (`4,144` in / `239` out, `2` requests, `4` actions, `34.0s` incl. 25s ITPM pacing)
  - `summarize` (page summarization): **PASS** (`3,431` in / `164` out, `2` requests, `1` action, `2.7s`)

*Offline deterministic tests do not prove universal live website compatibility; live benchmarks and manual production acceptance are tracked separately in [EVALUATIONS.md](docs/EVALUATIONS.md).*

- **Production Stack:** Chrome MV3 + React 18 / Vite 5 frontend, Python / FastAPI / Uvicorn on Render, Groq `qwen/qwen3.8-27b`, Supabase Auth + PostgreSQL, Cloudflare Pages static site + ZIP distribution, and GitHub Actions CI.

---

## Original Contributions vs. Open-Source Reuse

This project transparently adapts proven browser-agent primitives and pairs them with original end-to-end engineering (see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [third_party/kiki-oss-audit/](third_party/kiki-oss-audit/)):

- **Reused & Adapted (`kiki-group/kiki-oss`, MIT):** MV3 service-worker/content-bridge messaging pattern and initial DOM accessibility-tree / action-executor structure—heavily modified to remove direct browser-side LLM/audio calls, enforce `ref`-only execution, mask passwords, add `discoverInteractiveElements()`, heading-structured `read_page()`, and post-action verification.
- **Adapted Patterns (`nanobrowser/nanobrowser`, Apache-2.0):** Ported `Guards`, `CompletionDebt`, line-level `dom_diff`, `_ProviderRateGate` concepts, `waitForTabLoad`, and `since_seq` task restoration to Python/FastAPI and React.
- **Original Project Engineering:** FastAPI orchestrator & Groq native tool-calling adapter, Wispr Flow side-panel UX, Supabase Auth + PostgreSQL RLS persistence, HMAC-attested action receipts, zero-LLM semantic/episodic memory manager, false-memory-claim guard, `axe-core` accessibility suite, Render/Cloudflare deployment, and Playwright E2E harness.

---

## Installation

### For Users (No Local Setup or API Keys Required)

> Distributed as an unpacked Chrome extension ZIP (not listed on the Chrome Web Store).

1. Download [voice-browser-agent-extension.zip](https://extension-7g6.pages.dev/downloads/voice-browser-agent-extension.zip).
2. Extract the ZIP archive to a permanent folder on your computer.
3. Open `chrome://extensions` in Google Chrome and enable **Developer mode** (top-right).
4. Click **Load unpacked** and select the extracted folder containing `manifest.json`.
5. Click the **Voice Browser Agent** toolbar icon, sign up or sign in, and start speaking or typing.

### For Developers (From Source)

1. **Clone & configure environment:**
   ```bash
   git clone https://github.com/safaltasaxena/extension.git
   cd extension/voice-browser-agent
   ```
   Copy `.env.example` values into `backend/.env` and `frontend/.env` (`GROQ_API_KEY`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`).
2. **Apply database migration:** Run [001_initial_schema.sql](voice-browser-agent/supabase/migrations/001_initial_schema.sql) in the Supabase SQL Editor.
3. **Run backend:**
   ```bash
   cd backend
   python -m venv .venv
   # Activate .venv, then:
   pip install -r requirements.txt
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
4. **Build frontend & load extension:**
   ```bash
   cd ../frontend
   npm ci
   npm run build
   ```
   Load `voice-browser-agent/extension/` in `chrome://extensions` → **Load unpacked**.
5. **Run offline verification & package ZIP:**
   ```bash
   cd ../backend && MOCK_LLM=1 pytest tests/ -q
   cd ../frontend && npx vitest run
   cd .. && python scripts/package_extension.py
   ```

---

## Practical Example Commands

- **Open & navigate:** `"Open this website's privacy policy."`
- **Contextual question:** `"What does this page say about data retention?"`
- **Structured summary:** `"Summarize this page by section with key bullet points."`
- **Save preference:** `"Remember that my preferred country is India."`
- **Memory-assisted form fill:** `"Fill First Name with Alice, Email with alice@example.com, and select my preferred country."`
- **Live correction:** `"Actually, use Japan instead."` *(sent while a task is running)*
- **Previous task recall:** `"Did you successfully submit that form yesterday?"`

---

## Documentation & Repository Structure

- [Architecture](docs/ARCHITECTURE.md) · [Evaluations](docs/EVALUATIONS.md) · [Security](docs/SECURITY.md) · [Accessibility](docs/ACCESSIBILITY.md) · [Roadmap](docs/ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Third-Party Notices](THIRD_PARTY_NOTICES.md)

```text
.
├── .github/workflows/ci.yml              # GitHub Actions CI (backend, frontend, axe-core, browser E2E, secret scan)
├── docs/                                 # Architecture, evaluations, security, accessibility, roadmap
├── third_party/kiki-oss-audit/           # Upstream MIT reference & license
├── README.md
├── CONTRIBUTING.md
├── THIRD_PARTY_NOTICES.md
├── LICENSE
└── voice-browser-agent/
    ├── backend/                          # FastAPI app, orchestrator, tools, memory, Supabase store, Pytest
    ├── frontend/                         # React + Vite side panel, Vitest + axe-core tests
    ├── extension/                        # Chrome MV3 manifest, service worker, content scripts, sidepanel/
    ├── landing/                          # Cloudflare Pages site, auth/confirm.html, downloads/*.zip
    ├── e2e/                              # Playwright + Chromium extension E2E harness
    ├── scripts/                          # Extension ZIP packager & local verification script
    └── supabase/migrations/              # PostgreSQL schema, grants, and RLS policies
```

---

## Hackathon MVP & Future Roadmap

The current submission validates the core interaction model: users can speak naturally to understand and operate websites while retaining control, visibility, and personalization. See [ROADMAP.md](docs/ROADMAP.md) for the full roadmap.

### Built During the Hackathon (Verified)
- Voice-first browser interaction using Wispr Flow dictation into the side-panel input.
- General-purpose DOM-based browser automation (`12` browser action tools + `4` control tools).
- Contextual webpage intelligence (`read_page` heading hierarchy, `find_elements` beyond 400 controls, structured answers).
- Multi-action execution with parallel form-field batching.
- Interruptible execution (pause, resume, stop/cancel, and live mid-task corrections).
- Human approval and rejection gates bound to task version and target payload.
- Semantic and episodic memory (zero-LLM deterministic CRUD, consent controls, and verified task recall).
- Persistent conversation history with per-conversation asynchronous response binding.
- Action verification and HMAC-attested action receipts.
- Supabase authentication and Row-Level Security (RLS) account isolation.
- Tested prompt-injection and memory-poisoning defenses (`fixture-f-malicious-text.html`, `contains_false_memory_claim()`).
- Accessibility controls (keyboard navigation, `Escape` modals, ARIA status, `prefers-reduced-motion`, high-contrast mode, `axe-core` suite).
- Agent transparency and diagnostics (`AgentPanel` + `DiagnosticPanel`).
- Automated offline evaluations (`182` backend, `25` frontend, `10` browser regression, `9` offline extension E2E) and GitHub Actions CI.
- Hosted production deployment (Render API, Cloudflare Pages landing/ZIP, Supabase) and packaged extension distribution. *(Root `docker-compose.yml` is also included for key-less evaluation; live container execution awaits Docker Desktop daemon verification.)*

### Future Implementations *(Planned — Not Yet Implemented)*

- **Performance & Inference Economics:** Lower latency, further context/token optimization, complexity-based model routing, provider fallback / smaller local models, and improved caching.
- **Browser Intelligence:** Hybrid DOM + visual understanding, stronger support for complex dynamic SPAs, better iframe/Shadow DOM/canvas interaction, more robust multi-tab workflows, and improved recovery from DOM changes.
- **Voice Experience:** More seamless hands-free interaction, multilingual and Indian regional-language support, alternative speech provider support, and improved hands-free interruption/correction.
- **Memory & Personalization:** Advanced preference retrieval, optional reusable workflow templates, granular user-controlled retention, and richer personalization without extra inference cost.
- **Security & Reliability:** Expanded adversarial evaluations, stronger prompt-injection defenses, larger real-world website benchmarks, broader action verification, and independent security/accessibility audits.
- **Production & Distribution:** Chrome Web Store publication, cross-browser compatibility, horizontally scalable infrastructure, improved provider failure recovery, optional self-hosted deployment, and sustainable usage/pricing tiers.

---

## External Dependencies & Risk Mitigation

| Dependency | Role | Existing Safeguards | Proposed Fallback Strategy |
|---|---|---|---|
| **Groq (`qwen/qwen3.8-27b`)** | Native tool-calling inference | `_ProviderRateGate` ITPM/TPD pacing, graceful quota-exhaustion pause, offline `MOCK_LLM=1` mode | Configurable provider adapter (`gemini` / OpenAI-compatible) and future local/edge model routing |
| **Supabase** | Auth + PostgreSQL (RLS) | User-JWT PostgREST (no `service_role` key required), HMAC receipt attestation, `InMemoryPersistenceStore` for offline CI | Portable SQL migration (`001_initial_schema.sql`) and standard PostgreSQL compatibility for self-hosting |
| **Render** | FastAPI backend hosting | `ConnectionStatus` cold-start `"Server waking up"` state, bounded WS retries, stateless-safe reconnect (no replay) | Standard `Dockerfile` enables migration to any container host (Fly.io, Railway, Cloud Run, self-hosted) |
| **Cloudflare Pages** | Static landing + ZIP hosting | Static HTML/assets with zero runtime backend dependency; `scripts/package_extension.py` also builds local `dist/` ZIP | GitHub Releases / any static CDN |
| **Wispr Flow** | OS-level voice dictation | No SDK lock-in; standard textarea input supports keyboard typing and any OS dictation tool | Built-in text input (`Enter` / `Ctrl+Enter`) and future optional speech-provider adapters |

---

## License

Original project code is licensed under the [MIT License](LICENSE). Third-party components and their MIT / Apache-2.0 notices are documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
