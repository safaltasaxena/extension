# System Architecture

## 1. Deployment & Runtime Topology

```mermaid
flowchart LR
    User[User / Wispr Flow] --> SP[Chrome Side Panel\nReact + Vite]
    SP <-->|chrome.runtime| SW[MV3 Background\nService Worker]
    SW <-->|chrome.tabs| CS[Content Scripts\nobservation-engine / action-dispatch]
    CS <--> DOM[Active Webpage DOM]
    SW <-->|WSS /ws + Initial AUTH| API[FastAPI Backend\nRender]
    SP -->|HTTPS REST + Bearer JWT| API
    API --> Orch[Agent Orchestrator]
    Orch --> Prov[ToolCallingProvider\nGroq qwen/qwen3.8-27b]
    API <-->|User JWT + RLS| Supa[(Supabase\nAuth + PostgreSQL)]
    CF[Cloudflare Pages\nextension-7g6.pages.dev] -->|ZIP Download & Auth Confirm| User
```

- **Chrome MV3 Extension (`voice-browser-agent/extension/` & `frontend/`):** Runs locally in the user's browser. `service-worker.js` maintains the WebSocket connection to FastAPI, injects content scripts on demand, and routes `AGENT_OBSERVE` / `AGENT_EXECUTE` messages to the active tab.
- **FastAPI Backend (`voice-browser-agent/backend/`):** Hosted on Render (`https://extension-u1zs.onrender.com`). Manages task orchestration, rate limiting, deterministic memory routing, and user-scoped Supabase PostgREST persistence.
- **Supabase (`voice-browser-agent/supabase/migrations/001_initial_schema.sql`):** Provides email/password authentication and PostgreSQL persistence (`profiles`, `conversations`, `messages`, `tasks`, `action_receipts`, `user_memories`, `user_settings`) protected by Row-Level Security.
- **Cloudflare Pages (`voice-browser-agent/landing/`):** Serves the public product website (`https://extension-7g6.pages.dev`), direct extension ZIP (`/downloads/voice-browser-agent-extension.zip`), and email confirmation page (`/auth/confirm.html`).

---

## 2. Observe → Reason → Act → Verify Loop

1. **Observe (`observation-engine.js`):** Extracts up to `MAX_INTERACTIVE = 400` visible interactive elements, dialogs, headings, landmarks, notifications, and `3000` chars of compact visible text, assigning numeric `ref` IDs and a unique `observationId`. Beyond-400 elements are discovered on demand via `discoverInteractiveElements()` in `find_elements` / `get_links`, and `read_page()` extracts structured `h1`–`h4` sections.
2. **Reason (`provider.py`, `tools.py`):** `ToolCallingProvider` invokes Groq's native tool-calling API (`qwen/qwen3.8-27b`, `temperature=0.0`, parallel tool calls enabled) with context-selected tool subsets (`select_tools_for_context()`).
3. **Validate & Approve (`safety.py`, `orchestrator.py`):** Actions are validated against `ref`-only targets and the current `task_version`. Consequential actions (e.g., form submission) emit `TASK_APPROVAL_REQUIRED` and wait for explicit user approval bound to `(version, target, page_url, obs_id, payload)`.
4. **Execute & Verify (`action-dispatch.js`, `orchestrator.py`):** Content scripts verify `observationId` freshness, execute the action, wait adaptively (`1.5s` settle), and return structured post-action verification (`value`, `checked`/`unchecked`, DOM/URL `effect.verdict`) plus refreshed observation.
5. **Loop Guards (`guards.py`, `completion.py`):** `Guards` halts repeated no-effect actions; `CompletionDebt` prevents `done()` from succeeding without verified browser evidence.

---

## 3. Task State Machine & Reconnection

```mermaid
stateDiagram-v2
    [*] --> created
    created --> running
    running --> waiting_for_input: ask_user
    waiting_for_input --> running: user reply
    running --> waiting_for_approval: consequential action
    waiting_for_approval --> running: approved or rejected
    running --> paused: user pause or quota wait
    paused --> running: resume
    running --> completed: verified done
    running --> failed: unrecoverable error
    running --> cancelled: user stop or superseded
```

- **Single Active Execution:** A new `SUBMIT_COMMAND` on a tab supersedes any prior active orchestrator on that tab (unless waiting for clarification/approval, in which case the message routes into the active task).
- **Reconnection (`AgentPanel.jsx`, `/tasks/active`):** On reconnect, `syncActiveTask()` fetches active state and missed events (`since_seq`). If the backend restarted and `/tasks/active` returns `task: null` for a previously running task, the UI transitions it cleanly to `cancelled` without replaying consequential actions.

---

## 4. Context, Token Budget, and Memory Architecture

- **Token & Quota Management (`provider.py`, `dom_diff.py`):**
  - `select_tools_for_context()` reduces schema overhead by **30.6%–49.3%** offline (`NAV` 10 tools / `FORM` 13 tools) with `expand_tools` fallback.
  - `format_observation_diff()` sends line-level diffs on same-URL consecutive turns while preserving the baseline observation.
  - `_ProviderRateGate` enforces atomic `reserve()` / `commit()` / `release()` pacing (`7,000` ITPM / `200,000` TPD on `qwen/qwen3.8-27b`) and distinguishes temporary throttling from daily quota exhaustion.
- **Five-Layer Memory (`task_state.py`, `session_receipts.py`, `memory_manager.py`, `supabase_store.py`):**
  1. **Working Memory:** Current goal, user values, corrections, and progress (`WorkingMemory`).
  2. **Session Memory:** Per-user `SessionReceiptStore` of verified outcomes in the active backend process.
  3. **Conversation Memory:** Persisted `conversations` and `messages` (bounded retrieval; `TASK_QUESTION` clarifications, completions, failures, and interruptions persisted per originating `conversation_id`).
  4. **Episodic Memory:** Persisted `tasks` and HMAC-attested `action_receipts` answering cross-session recall queries with zero LLM calls.
  5. **Semantic Memory:** Explicitly consented `user_memories` (`memory_key` deduplicated updates), retrieved deterministically within a `1,800`-character (~450–500 token) budget and framed as untrusted contextual data.

---

## 5. Key Engineering Trade-Offs

- **Single-Instance In-Memory Orchestration vs Redis:** Active orchestrator loops and `UserRateLimiter` stay in-process to keep deployment lightweight on Render free tier; horizontal scaling would require externalizing runtime task state.
- **Deterministic Zero-LLM Memory Routing:** Explicit memory CRUD and direct personal recall use deterministic pattern matching rather than extra LLM classifier calls, saving latency and provider quota while keeping memory mutations strictly separate from untrusted webpage reasoning.
- **User-JWT PostgREST vs Service-Role Key:** Backend persistence forwards the authenticated user's JWT to Supabase PostgREST rather than holding a `service_role` key, ensuring PostgreSQL RLS is enforced on every query.
