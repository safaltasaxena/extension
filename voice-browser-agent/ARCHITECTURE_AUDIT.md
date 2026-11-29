# Voice Browser Agent — Comparative Architecture & Source-Code Audit

**Date:** 2026-11-29  
**Scope:** Comparative audit of our current Phase 3 Voice Browser Agent (`voice-browser-agent/`) against:
- **Priority 1:** `nanobrowser/nanobrowser` (`f24c0cb`, Apache-2.0)
- **Priority 2:** `browser-use/browser-use` (`456ff15`, MIT)
- **Selective:** `kiki-group/kiki-oss` (`bfb415f`, MIT), `vercel-labs/agent-browser` (`3f43a2a`, Apache-2.0), `browserbase/stagehand` (`2290e72`, MIT)

> **Executive Verdict:** **Selectively refactor our agent core** (keep FastAPI + WebSocket/REST + Chrome Extension MV3 + React + our safety/approval/interruption contracts, and **replace the single-action loop + prompt/DOM protocol** by adapting proven components from **Nanobrowser** (`f24c0cb`) and **Kiki OSS** (`bfb415f`)). Do **not** adopt Browser Use 1.0's arbitrary Python REPL execution model, which conflicts with our allowlisted action security and explicit approval gates.

---

## 1. Root-Cause Analysis of Current Problems

Every reported production failure maps directly to specific defects in our current codebase:

| # | Reported Problem | Root Cause in Our Source Code |
|---|---|---|
| 1 | **Groq `openai/gpt-oss-120b` exhausts 8K TPM after very few tasks** | `provider.py` sends `_SYSTEM_PROMPT` (~1,800 chars) + up to 2,400 chars `observation_compact` + context on **every single action** (~1,100–1,450 input tokens/call) plus reasoning+JSON output tokens (~150–400/call). With 1 action per LLM call and uncancelled background orchestrators, a 5-step task consumes ~6,500–9,250 tokens—immediately hitting Groq's 8K TPM ceiling. |
| 2 | **Simple navigation generates 9+ LLM calls** | `action-executors.js:225` sets `window.location.href = resolved` and returns `{ ok: true, navigating: true }` immediately; `action-dispatch.js:100-102` skips `waitForDOMSettled` and returns `executed`. `orchestrator.py` then sleeps `SETTLE_TIMEOUT = 3.0s`, fires `AGENT_OBSERVE` into a loading/re-injecting tab, ignores any `result["observation"]`, and loops on incomplete/unchanged snapshots or `REOBSERVE`. |
| 3 | **Repeated `ACT` decisions without meaningful progress** | `orchestrator.py` has no action-signature / no-effect loop guard. Worse, `action-dispatch.js:166-171` marks every `CLICK` as `verified = true` regardless of whether the DOM or URL changed, resetting `state.consecutive_failures = 0` (`orchestrator.py:610`) so ineffective clicks can repeat up to `max_steps = 40`. |
| 4 | **Excessive latency in multi-action tasks** | Per-action fixed overhead: 1 serial LLM call + `waitForDOMSettled(3000, 100)` (`action-dispatch.js:105`) + wasted `extractSnapshot()` (`action-dispatch.js:109`, discarded by `orchestrator.py`) + hardcoded `await asyncio.sleep(3.0)` (`orchestrator.py:617`) + a second `AGENT_OBSERVE` WebSocket/content-script roundtrip = **3.1–6.0s pure overhead per action** before LLM latency. |
| 5 | **Previous orchestrators continue consuming tokens alongside new tasks** | `ws.py:165-168` (`_handle_submit_command`) spawns a new `Orchestrator` without cancelling active orchestrators in `_orchestrators` (`orchestrator.py:53`). Old tasks continue observing, calling the LLM, and competing for the same tab and TPM quota. |
| 6 | **Task controls and timeline disappear after navigation** | `AgentPanel.jsx:46-55` and `App.jsx:28` store task state only in React component state. `useBackend.js:72` queries `GET_CONNECTION_STATUS` and `GET_ACTIVE_TAB` on mount/navigation, never restoring the active task via `GET /tasks` or replaying missed events. |
| 7 | **Corrections sometimes reach older tasks** | Because old orchestrators are not superseded on new `SUBMIT_COMMAND`, older tasks continue emitting events (`TASK_PROGRESS` / `TASK_QUESTION`) and `AgentPanel` dispatches `POST /tasks/{taskId}/message` to whichever `taskId` is currently held in state; `agent_routes.py:84` also accepts messages for any non-terminal task without active-task ownership checks. |
| 8 | **Local Qwen3 4B inference took >3 minutes** | `provider.py` sends no `reasoning_effort` / thinking-suppression control (Qwen3 4B generates long `<think>` chains per turn on local hardware), has no per-server concurrency slot limiter (unlike Nanobrowser `limiter.ts`), and repeats 1,200+ token prompts for every single action. |

---

## 2. Side-by-Side Architecture Comparison (8 Dimensions)

| Dimension | Our Current Implementation | Nanobrowser (`f24c0cb`) | Browser Use 1.0 (`456ff15`) | Selective (`kiki-oss`, `agent-browser`, `stagehand`) |
|---|---|---|---|---|
| **1. Agent Architecture & Loop** | Python FastAPI `Orchestrator._run()` (`orchestrator.py:196`): 1 `AGENT_OBSERVE` → 1 LLM JSON decision → 1 `AGENT_EXECUTE` → 3s sleep → repeat. | TypeScript `runLoop` (`src/agent/loop.ts`): turns of 1 model call + **tool batch**; browser policy in 6 hooks; diff receipts inside tool results (`receipt.effect.verdict`, `page.diff.ops`). | Pydantic AI + persistent Python REPL (`browser_use/agent/loop.py`): LLM writes Python cells calling `bu.*` / `cdp()` helpers (`ax.py`). | `kiki-oss` (`prompts.js:5-120`): Tier-1 single action vs Tier-2 JSON action array. `stagehand`: `observe`/`act`/`extract` primitives. |
| **2. LLM Providers, Reasoning & Tool Calling** | `BaseLLMProvider` (`provider.py`): `AsyncGroq` + `google-genai` async; raw JSON text parsing (`parse_model_response`), no native tool calling, no `reasoning_effort` / model capability table. | `src/llm/providers.ts` + `catalogue.ts` + `profiles.ts` + `run.ts`: native AI SDK tool calling (`toToolSet`), per-model `ModelProfile` (`reasoning: 'none'|'optional'|'always'`, `wire` effort map, `learnFrom` fallback). | `browser_use/llm/` + Pydantic AI `Model`: native tool calling, `REASONING = (None, 'low', 'medium', 'high')`, cost calc via `genai_prices`. | `kiki-oss` (`model-config.js`): provider abstraction over OpenAI/Anthropic/Gemini; `stagehand`: structured Zod schemas. |
| **3. Prompt, Compression, DOM Filtering & Caching** | Full `_SYSTEM_PROMPT` + last 4 turns + 2,400-char `observation_compact` re-sent every turn (`build_prompt`). `observation-engine.js` caps at 400 elements + 5,000 visible text chars. No diffing, no elision. | **Stable cached system prefix** (`prompt.ts:1`); **line-level LCS DOM diffs** (`diff.ts:12` `diffLines`, `compactOps`); **two-stage context management**: `elision.ts` (`planElision` replaces old page payloads with `[tab X rev Y: page content elided]`) + `compaction.ts` (`ledgerLines` + summary). | `ax.py` uses CDP `Accessibility.getFullAXTree` filtered to controls (`CONTROLS`) + marks `*` for new ids since last look; `loop.py` prunes images (`PRUNE_IMAGES_AT=20`) in batches to preserve prompt cache. | `agent-browser` (`snapshot.ts`): ultra-compact AX tree with `@eN` refs. `stagehand`: action/selector caching across runs. |
| **4. Planning, Batching & Adaptive Waiting** | Strictly 1 action/turn. `action-dispatch.js:105` waits `waitForDOMSettled(3000,100)` + extracts `freshObs` (ignored!) + `orchestrator.py:617` sleeps `SETTLE_TIMEOUT=3.0s`. | **Multi-tool batching** + `fill_form` tool (`tools.ts:73`); `stopsBatch()` (`loop.ts:143`) halts batch only on error, handover, navigation, newTab, or `effect.verdict==='none'`. `evidence.ts:16-18`: adaptive `POLL_MS=100`, `CAP_MS=1500`, `NAVIGATION_READY_MS=5000`. | Chains multiple `bu.click`/`bu.type` calls in one Python cell (`ax.py:95`); `PROBE_JS` (`ax.py:109`) watches DOM mutations + same-origin iframes adaptively. | `kiki-oss` (`prompts.js:108`): Tier-2 returns an ordered array of actions for the current page, stopping before navigation. |
| **5. Progress Detection, Verification & Recovery** | `consecutive_failures >= 3` only; `CLICK` always returns `verified=True` (`action-dispatch.js:168`), masking no-op loops. `COMPLETE` blocked only if `consecutive_failures > 0`. | `guards.ts:45` (`Guards.record`): `REPEAT_LIMIT=3` in `REPEAT_WINDOW=6`, `NO_EFFECT_NUDGE=2`, `NO_EFFECT_STOP=3` using `receipt.effect.verdict`. `completion.ts` (`createsDebt`, `clearsDebt`, `refusal`): refuses `done(success)` until unseen mutations are verified. | `check_loop` (`repl/session.py`) + `checked_delivery` / `DELIVERY_REPAIR` (`loop.py:94`) for one final delivery turn on budget/error. | `kiki-oss` lacks formal verification debt; `stagehand` verifies DOM selector resolution before acting. |
| **6. Task Lifecycle, Concurrency, Cancellation & Corrections** | `_orchestrators` dict has no single-active-task enforcement on `SUBMIT_COMMAND` (`ws.py:165`). `add_user_message` bumps `version` and cancels `_model_task`; `PendingApproval` binds action, payload, target, obs, version. | Background worker owns active run per conversation/tab group; `takeSteering()` (`loop.ts:78`) injects mid-run user corrections cleanly; `AbortSignal` aborts in-flight LLM stream & tool batch. | `asyncio.create_task(agent.run())` + `task.cancel()` (`service.py:77`); single run per `Agent` instance. | `kiki-oss` (`state-machine.js`): single global FSM (`IDLE→LISTENING→PROCESSING→EXECUTING→PAUSED`) with `cancelToIdle()`. |
| **7. Navigation, Reconnection & UI Restoration** | `useBackend.js` checks `GET_CONNECTION_STATUS` on mount, but `AgentPanel.jsx` holds timeline/controls only in ephemeral React state—lost on navigation/reopen. | `PanelClient` (`side-panel/client.ts:6`) reconnects port and sends `subscribe` with `sinceSeq` to replay missed events; `restore.ts` (`planRestore`) recovers interrupted runs/cards from store. | CLI/library `AgentHistoryList` + `RunRecorder` (`telemetry/recorder.py`) persist step history. | `kiki-oss` injects floating `chat-window.js` into page DOM (re-created on every navigation). |
| **8. Rate Limits, Retries & Latency** | `provider.py` retries transient 429s up to 2× (`_MAX_BACKOFF_SECONDS=10s`), stops immediately on quota exhaustion, pauses task resumably. No concurrency limiter for local servers. | `stream.ts:80` (`DEFAULT_RETRY`: 3 attempts, exponential backoff + jitter + `Retry-After`); `limiter.ts` (`withSlot`) serializes requests per local server (`max=1`). | Pydantic AI retries `TRANSIENT` errors (`ModelRateLimitError`, `ModelServerError`); stream/model timeouts (`MODEL_TIMEOUT_S=300`). | `kiki-oss` (`api-client.js`): simple fetch without `withSlot` or `Retry-After` parsing. |

---

## 3. Exact Reusable Source Components

| Component | Upstream Source | What It Does | Reuse Mode & Compatibility | License & Dependencies |
|---|---|---|---|---|
| **Loop & No-Effect Guards** | `nanobrowser` (`f24c0cb`) `src/agent/guards.ts` (`Guards`, `signature`) | Tracks `(tool, args) -> effect.verdict` over window=6; nudges at 2 no-effect calls, stops at 3; stops at 5 consecutive errors. | **Direct Python port** (~85 lines) into `backend/app/agent/guards.py`. Zero new deps. | Apache-2.0. Fully compatible with FastAPI. |
| **Verification Debt Tracker** | `nanobrowser` (`f24c0cb`) `src/agent/completion.ts` (`createsDebt`, `clearsDebt`, `refusal`) | Tracks unverified mutations by `(tabId, rev)` and refuses `COMPLETE` until a newer observation/diff clears the debt. | **Direct Python port** (~70 lines) into `backend/app/agent/completion.py`. | Apache-2.0. Stronger than our `consecutive_failures > 0` check. |
| **Line-Level DOM Diffing** | `nanobrowser` (`f24c0cb`) `src/browser-control/core/perception/diff.ts` (`diffLines`, `compactOps`) | Computes compact edit scripts (`keep` counts + `add`/`remove` lines) when page structure changes incrementally. | **Adapt** to JS (`observation-engine.js`) or Python (`orchestrator.py`) to send diffs instead of full 2.4KB snapshots after actions. | Apache-2.0. Pure logic, zero deps. |
| **Context Elision** | `nanobrowser` (`f24c0cb`) `src/agent/elision.ts` (`planElision`, `elideText`) | Replaces older page payloads with `[tab X rev Y: page content elided]` while keeping receipts and user words verbatim. | **Adapt** into `provider.py` / `task_state.py` if multi-turn message history is introduced. | Apache-2.0. Pure logic. |
| **Adaptive Evidence & Navigation Settle** | `nanobrowser` (`f24c0cb`) `src/browser-control/core/interaction/evidence.ts` (`Evidence`, `POLL_MS=100`, `CAP_MS=1500`, `NAVIGATION_READY_MS=5000`) | Polls DOM/network/URL baseline vs post-action state and classifies `effect.verdict` (`changed` vs `none`). | **Adapt** into `action-dispatch.js` + `service-worker.js` (wait for `chrome.tabs.onUpdated` `status === 'complete'` on `navigating: true`!). | Apache-2.0. Replaces hardcoded 3.0s `SETTLE_TIMEOUT`. |
| **Model Capability & Reasoning Profiles** | `nanobrowser` (`f24c0cb`) `src/llm/catalogue.ts`, `profiles.ts`, `run.ts` (`sentEffort`) + `limiter.ts` (`withSlot`) | Per-model `reasoning` support (`none`/`optional`/`always`), `wire` effort mapping, and `withSlot(key, 1)` queue for local servers. | **Adapt** into `backend/app/agent/provider.py` (adds `reasoning_effort="none"` / `/no_think` for fast Qwen3 4B & Groq GPT-OSS). | Apache-2.0. Zero extra deps. |
| **Side-Panel Sequence Replay** | `nanobrowser` (`f24c0cb`) `src/side-panel/client.ts` (`PanelClient`, `sinceSeq`) | Tracks `lastSeq` and replays missed events on reconnect/navigation/reopen. | **Adapt** into `backend/app/api/agent_routes.py` (`GET /tasks/active` + `events` since seq) and `useBackend.js` / `AgentPanel.jsx`. | Apache-2.0. Preserves React + FastAPI. |
| **Batch Form Tool (`fill_form`)** | `nanobrowser` (`f24c0cb`) `src/agent/tools.ts` + `kiki-oss` (`bfb415f`) `prompts.js` (`TIER2_SYSTEM`) | Allows filling multiple fields in 1 LLM decision, executed sequentially in the content script until completion or page change. | **Adapt** `fill_form` / `actions: [...]` batch schema into `provider.py`, `safety.py`, `orchestrator.py`, and `action-dispatch.js`. | Apache-2.0 / MIT. Cuts form LLM calls by 60–75%. |

> **Why not reuse Browser Use 1.0's `loop.py` (`456ff15`) directly?** Browser Use 1.0 executes arbitrary LLM-generated Python inside a persistent REPL (`browser_use/repl/`). Reusing that core would violate our allowlisted action security model, break per-action payload/target/version approval gates, and drop our Chrome extension MV3 content-script boundary. Its `ax.py` control filtering (`CONTROLS`) is useful as a reference only.

---

## 4. Evidence-Backed Efficiency Comparison

### Measured Baseline (Instrumented Offline Execution)

Executed offline against our current `Orchestrator` + `build_prompt()` (`backend/app/agent/orchestrator.py`, `provider.py`) using `scratch/bench_compare.py` (zero paid API calls):

| Task | Current Measured LLM Calls | Current Measured `AGENT_OBSERVE` Roundtrips | Current Measured `AGENT_EXECUTE` Calls | Current Measured Prompt Chars | Current Est. Input Tokens (`chars/4`) |
|---|---:|---:|---:|---:|---:|
| **Simple Navigation** (`Go to form` -> `navigate` -> `COMPLETE`) | **2** *(ideal)* / **9+** *(in practice with `navigating: true` race & `REOBSERVE`)* | **2** *(ideal)* / **9+** *(real)* | **1** | `3,513 + 2,791 = 6,304` | **1,575** *(ideal)* / **~7,000+** *(real 9-call loop)* |
| **3-Field Form Fill** (`Ada`, `Lovelace`, `ada@example.com` -> `COMPLETE`) | **4** *(+1 for submit = 5)* | **4** *(+1 = 5)* | **3** | `2,749 + 2,834 + 2,851 + 2,868 = 11,302` | **2,824** *(+~720 for submit = ~3,544)* |

### Source-Based Comparison vs. Target (Nanobrowser Batch + Diff + Post-Action Reuse)

| Metric | Our Current Core (Measured / Observed) | Target Refactored Core (Estimated from Nanobrowser `loop.ts` + `diff.ts` + `evidence.ts`) | Basis |
|---|---|---|---|
| **Simple Navigation (LLM Calls)** | 2 ideal / 9+ real (loading race) | **1–2 calls** (deterministic `waitForTabLoad` + URL match / `navigate` returns settled page state) | Eliminates `navigating: true` blind race (`action-dispatch.js:100`) and redundant `AGENT_OBSERVE`. |
| **3-Field Form Fill (LLM Calls)** | **4–5 calls** (1 per field + complete) | **2 calls** (`observe` -> batched `fill_form` [3 fields] -> `COMPLETE` via diff receipt) | Nanobrowser `fill_form` (`tools.ts:73`) + `action-dispatch.js` already returns `freshObs`! |
| **Input Tokens (3-Field Form)** | **2,824–3,544 tokens** | **~1,200–1,450 tokens** (**~55–60% reduction**) | Only 2 prompts instead of 4–5, plus compact diff/unchanged delta instead of full 2.4KB snapshot each turn. |
| **Per-Action Wait Latency** | **3.1–6.0s** fixed/settle overhead per action | **0.2–1.5s** adaptive (`POLL_MS=100`, `CAP_MS=1500`) | Removes `SETTLE_TIMEOUT=3.0s` (`orchestrator.py:617`) and reuses post-action snapshot. |
| **Local Qwen3 4B Latency** | **>180s** (unbounded `<think>` + serial turns + no slot limit) | **~10–25s** (estimate) | `reasoning_effort="none"` suppresses multi-thousand-token `<think>` chains + batching halves turns + `withSlot(1)` prevents queue collisions. |

*(Note: Target figures are source-based architectural estimates derived from Nanobrowser's `loop.ts`, `diff.ts`, `evidence.ts`, and `tools.ts`, not live model runs.)*

---

## 5. Recommended Target Architecture

**Recommendation:** **Selectively refactor our agent core** while preserving our FastAPI backend, Chrome Extension MV3 bridge, React side panel, Wispr Flow compatibility, and all Phase 3 safety/interruption/approval invariants (plus future Supabase persistence).

```mermaid
flowchart LR
    UI["React Side Panel\n(AgentPanel + useBackend)"] <-->|"WS + GET /tasks/active\n(seq replay on nav/reopen)"| API["FastAPI Backend\n(ws.py + agent_routes.py)"]
    API -->|"Supersedes prior active task"| ORCH["Refactored Orchestrator\n- Guards (no-effect/repeat)\n- Debt Tracker (completion.ts)\n- Batch Action Loop\n- Approval & Version Gate"]
    ORCH <-->|"Native tool / structured JSON\n+ reasoning_effort + withSlot"| LLM["Provider Layer\n(Groq AsyncGroq / Gemini / Local)"]
    ORCH <-->|"AGENT_OBSERVE / AGENT_EXECUTE\n(reuses post-action obs/diff)"| SW["Service Worker\n(waits tab load on navigate)"]
    SW <-->|"OBSERVE / EXECUTE_ACTION"| CS["Content Scripts\n(diff + fill_form + adaptive settle)"]
```

---

## 6. Prioritized Migration Plan

| Priority | Work Item | Exact Files Affected | Impact |
|---|---|---|---|
| **P0** | **Supersede active tasks & fix stale/duplicate routing** | `backend/app/api/ws.py`, `backend/app/agent/orchestrator.py`, `backend/app/api/agent_routes.py` | On `SUBMIT_COMMAND`, cancel/stop any active orchestrator for the tab/session before starting the new one; reject messages to superseded tasks. Fixes #5 and #7 immediately. |
| **P0** | **Eliminate redundant `SETTLE_TIMEOUT=3s` & double-observe** | `backend/app/agent/orchestrator.py`, `extension/content/action-dispatch.js`, `extension/background/service-worker.js` | Reuse `result["observation"]` returned by `action-dispatch.js:120` instead of issuing a second `AGENT_OBSERVE`; replace `SETTLE_TIMEOUT=3.0` with 0s; adapt `evidence.ts` (`POLL_MS=100`, `CAP_MS=1500`); await `chrome.tabs.onUpdated` `complete` (cap 5s) when `navigating: true`. Fixes #2 and #4. |
| **P1** | **Port Nanobrowser `Guards` & `CompletionDebt`** | New `backend/app/agent/guards.py`, `backend/app/agent/completion.py`, `extension/content/action-dispatch.js`, `orchestrator.py` | Measure actual DOM/URL mutation for `CLICK` (stop lying `verified=true` when nothing changed); nudge after 2 no-effect calls and stop after 3; refuse `COMPLETE` if mutation debt is open. Fixes #3. |
| **P1** | **Add `fill_form` / bounded action batching + DOM diffs** | `provider.py`, `safety.py`, `orchestrator.py`, `action-dispatch.js`, `observation-engine.js` | Allow 1 LLM turn to propose a bounded batch (e.g. `fill_form` across fields up to any consequential submit), validated per-item by `safety.py` and halted on DOM/URL change (`stopsBatch`). Send line diffs (`diffLines`) on same-URL updates. Fixes #1 and #4. |
| **P1** | **Frontend state restoration on navigation/reopen** | `backend/app/api/agent_routes.py` (`GET /tasks/active`), `frontend/src/hooks/useBackend.js`, `AgentPanel.jsx` | On mount / tab change / WS reconnect, fetch active task summary + recent events (`sinceSeq`) so controls, timeline, and pending approval cards survive navigation. Fixes #6. |
| **P2** | **Reasoning-effort control & local concurrency slot (`withSlot`)** | `backend/app/agent/provider.py` | Add `LLM_REASONING_EFFORT` (default `"none"`/`"low"` for navigation/forms) and `withSlot(key, max=1)` for local OpenAI-compatible/Ollama endpoints. Fixes #8. |
| **P2** | **Supabase memory integration (Phase 4)** | `backend/app/agent/agent_state_store.py` | Swap in-memory `AgentStateStore` behind a repository interface to persist `AgentTaskState`, event logs (for `sinceSeq` replay), and user memory in Supabase. |

---

## 7. Expected Improvements, Risks & Unresolved Questions

### Expected Improvements
- **Token Usage:** **55–70% fewer input tokens per multi-step task** (batching + diff snapshots + zero zombie orchestrators), keeping typical tasks comfortably under Groq's 8K TPM limit.
- **LLM Calls:** Simple navigation drops from **9+ calls -> 1–2 calls**; 3-field form fill drops from **4–5 calls -> 2 calls**.
- **Latency:** Removes **3.1–6.0s of wasted wait/re-observe per action**; local Qwen3 4B drops from **>3 minutes** to tens of seconds once thinking tokens are capped.
- **Reliability & UX:** Zero duplicate background runs, accurate no-effect loop termination, and persistent timeline/controls across page navigations.

### Risks & Mitigations
- **Batching vs. Approval Safety:** A batched `fill_form` must NEVER bundle a consequential `click(Submit)` without pausing for explicit `PendingApproval`. *Mitigation:* `safety.py` validates every item in a batch and splits/stops before any consequential action (`stopsBatch`).
- **Diff Desync Across Navigations:** Line diffs (`diffLines`) only apply on the same document. *Mitigation:* Always send a full snapshot whenever `url` or `observationId` resets across navigation (matching Nanobrowser `diff.ts`).
- **SPA Async Renders:** Reducing settle from 3s to 1.5s adaptive could miss slow XHR renders. *Mitigation:* Keep `wait_for_state` tool available and track network/DOM quiescence via `MutationObserver`.

### Unresolved Questions
1. **Groq `openai/gpt-oss-120b` Reasoning Effort:** Does Groq's endpoint for `openai/gpt-oss-120b` accept `reasoning_effort="low"` without HTTP 400 (as Nanobrowser `run.ts` probes via `noneRetry`)? Needs a 1-call live check during P2 implementation.
2. **Native Tool Calling vs. Strict JSON Schema:** Groq's `openai/gpt-oss-120b` and Gemini 2.5 Flash both support native tool calling, whereas some local 4B GGUF servers have flaky tool-call parsers. Keep structured JSON as fallback for local endpoints.
3. **Target Retention Policy for Supabase:** When migrating `AgentStateStore` in Phase 4, should full DOM snapshots be elided before persisting to Supabase to minimize storage and avoid storing PII? (Recommended: yes—persist only `to_summary()` + `logs` + `events`, matching Nanobrowser `elision.ts`.)
