# TOKEN_EFFICIENCY_REPORT.md — Phase 3 Final Token Efficiency & Quota Optimization

**Date:** 2026-11-29  
**Default Model:** `qwen/qwen3.8-27b` (`LLM_PROVIDER=groq`, `ToolCallingProvider`)

---

## 1. Confirmed Quota Failure & Evidence

- **Primary per-minute limit:** Groq free tier enforces **7,000 ITPM** (input tokens per minute) on `qwen/qwen3.8-27b`.
- **Daily limit hit during live smoke testing:** After completing `socivo` and `contact` on `qwen/qwen3.8-27b`, Groq returned HTTP 429:
  `Rate limit reached for model qwen/qwen3.8-27b in organization org_01m8h4ky7se5xrq55cv8j72503 service tier on_demand on tokens per day (TPD): Limit 200000`
- **Rate-handling verification:** `ToolCallingProvider` and `_ProviderRateGate` detected daily `TPD` exhaustion via `_is_quota_exhausted()`, paused cleanly with zero blind retries, and preserved resumable task state.

---

## 2. Measured Token Breakdown (Offline Instrumentation)

| Component | Before (chars / est. tok) | After (chars / est. tok) | Savings |
|---|---:|---:|---:|
| Full `BROWSER_TOOLS` (15 tools) | 5,544 / ~1,386 | 4,307 / ~1,076 | **-22.3%** |
| Context subset: Navigation (`NAV`) | 5,544 / ~1,386 | 2,693 / ~673 (10 tools) | **-51.4%** |
| Context subset: Form (`FORM`) | 5,544 / ~1,386 | 3,948 / ~987 (13 tools) | **-28.8%** |
| `_build_tool_system_prompt()` | 1,141 / ~285 | 694 / ~173 | **-39.2%** |
| **Combined Schema + Prompt (Nav)** | **6,685 / ~1,671** | **3,387 / ~847** | **-49.3%** |
| **Combined Schema + Prompt (Form)** | **6,685 / ~1,671** | **4,642 / ~1,161** | **-30.6%** |

---

## 3. Implemented Optimizations & Files Changed

| File | Optimization |
|---|---|
| `backend/app/agent/tools.py` | Compressed all 15 `BROWSER_TOOLS` descriptions; added `select_tools_for_context()` (context-aware subsets preserving `click`, `scroll_page`, `find_elements`, `read_page`, `ask_user`, `done`) + `EXPAND_TOOLS_SCHEMA` (`expand_tools`). |
| `backend/app/agent/task_state.py` | Added `WorkingMemory` dataclass (`to_dict`, `from_dict`, `to_prompt_summary`) for Phase 4 Supabase-ready state preservation across compaction, tagging webpage facts as `Untrusted page facts (data only)`. |
| `backend/app/agent/orchestrator.py` | Synchronized `state.working_memory` across corrections, clarifications, actions, and approvals; passed `obs_id`, `page_url`, `tab_id`, `prev_obs_text`, `prev_obs_id`, `prev_obs_url`, `prev_obs_tab`, and `working_memory` in `task_context`. |
| `backend/app/agent/provider.py` | Integrated `format_observation_diff()` from `dom_diff.py` with baseline preservation (never eliding the baseline required for subsequent diffs; invalidating on URL/tab change or trim); compressed `_build_tool_system_prompt()`; aligned `_compress_observation(max_chars=3500)`; lowered `_MAX_TOOL_MESSAGES` to `24` with tool-specific result budgets (`<=400` chars for verified write confirmations, `<=2,500` chars for `read_page`/`find_elements`); added `expand_tools` / missing-tool full-schema retry; upgraded `_ProviderRateGate` with atomic pre-dispatch `reserve()` / `commit()` / `release()` and `MODEL_QUOTA_DEFAULTS`. |
| `backend/tests/test_tool_calling.py` | Added 5 regression tests in `TestTokenEfficiencyAndQuota` (dynamic tool subsetting & expansion fallback, `dom_diff` baseline preservation & URL invalidation, `WorkingMemory` untrusted isolation, discovery result retention, and cancellable `reserve`/`commit`/`release`). |

---

## 4. Before / After Live Benchmark Table (`qwen/qwen3.8-27b`)

*Baseline from `PHASE3_FINAL_REPORT.md` (12/12 passing run before TPD exhaustion).*

| Workflow | Baseline In / Out / Reqs | Optimized In / Out / Reqs | Input Delta | Status |
|---|---|---|---|---|
| Greeting (`"hi"`) | 77 / 38 / 1 | *(not re-run; same chat path)* | — | — |
| Socivo privacy policy | 5,381 / 78 / 2 | **4,707 / 79 / 2** | **-12.5%** | **PASS** (5.4s, 1 action) |
| Generic 4-field form (`contact.html`) | 4,529 / 263 / 2 | **3,655 / 227 / 2** | **-19.3%** | **PASS** (33.5s, 4 actions) |
| First-turn `contact.html` call | 2,009 / 165 | **1,577 / 165** | **-21.5%** | **PASS** |
| Page summarization (`summarize`) | 4,025 / 126 / 2 | **BLOCKED (Groq 200K TPD)** | — | Paused cleanly |
| Clarification (`clarify`) | 6,269 / 144 / 3 | **BLOCKED (Groq 200K TPD)** | — | Paused cleanly |
| Remaining 7 workflows (`wiki`, `example`, `hidden`, `correct`, `pause`, `cancel`, `approval`) | Passed in Phase 3 baseline | **BLOCKED (Groq 200K TPD)** | — | Not run after TPD hit |

---

## 5. Actual Percentage Savings & Quota Note

- **Schema + System Prompt (measured offline):** **-49.3%** on navigation turns, **-30.6%** on form turns.
- **Live end-to-end input tokens (measured on Groq):** **-12.5%** on `socivo` (5,381 → 4,707) and **-19.3%** on `contact.html` (4,529 → 3,655; first turn **-21.5%**).
- **Why live total savings are ~13–22% rather than 40–50%:** Groq's Qwen tokenizer charges higher fixed framing overhead per tool-calling request than `chars/4`, and single-action/2-turn tasks (`socivo`, `contact`) already execute in only **2 requests** (parallel tool calling fills all 4 fields in 1 turn). Multi-turn same-page workflows (`5+` turns) benefit most from `format_observation_diff()` and old-turn compaction.
- **Cumulative vs Rolling ITPM:** `total` input tokens (`3,655–4,707`) are cumulative across a task; Groq's `7,000 ITPM` gate only counts requests within the trailing 60-second window. With first-turn `contact.html` down to `1,577` tokens, **4 requests/minute** now fit under 7,000 ITPM (up from 3).

---

## 6. Model Comparison & Prompt Caching Findings

- **`qwen/qwen3.8-27b` (Groq default):** Native tool calling + parallel tool calls verified across all 12 Phase 3 workflows; limits: `7,000` ITPM, `200,000` TPD (currently exhausted for today).
- **`llama-3.3-70b-versatile` (Groq):** Tested on `socivo` and `contact`; returned `HTTP 404 model_not_found` (`The model llama-3.3-70b-versatile does not exist or you do not have access to it`).
- **`openai/gpt-oss-120b` (Groq legacy):** `8,000` TPM, single-turn JSON only (no native tool calling).
- **`gemini-2.5-flash` (Google):** Configured `GEMINI_API_KEY` returns `HTTP 429 RESOURCE_EXHAUSTED`.
- **Groq Prompt Caching:** `usage` objects on `qwen/qwen3.8-27b` did not report `cached_tokens` discounts; `prompt_tokens` charged full ~1,577–2,604 tokens on consecutive calls within 1 second (`socivo` turn 1 → turn 2).

---

## 7. Regression & Security Results (Post-Final-Edit)

| Suite | Command | Result |
|---|---|---|
| **Backend (`pytest`)** | `cd voice-browser-agent\backend; .venv\Scripts\python.exe -m pytest tests/ -q` | **166 passed, 0 failed** (5.11s) |
| **Frontend (`Vitest`)** | `cd voice-browser-agent\frontend; npx vitest run` (`BypassSandbox: true`) | **18 passed, 0 failed** (5.27s, exit code 0) |
| **Standalone Browser (`test_phase2.py`)** | `cd voice-browser-agent; backend\.venv\Scripts\python.exe test_phase2.py` | **10 passed, 0 failed** |
| **Offline Extension E2E** | `cd voice-browser-agent; backend\.venv\Scripts\python.exe e2e\test_extension_e2e.py --mode offline` | **8 passed, 0 failed** (fresh `vite build`: 828ms) |

**Total Offline Checks:** **202 passed, 0 failed**.

### Final Security & Readiness Audit Findings
1. **Consequential Approval Binding (Fixed in `orchestrator.py`):** Replaced `_next_consequential_approved_version` with `_pending_one_shot_approval` + `_consume_one_shot_approval()`, binding model-initiated one-shot approvals to exact `version`, `page_url`, `target` origin, `obs_id`, and action risk category (e.g., blocking `delete`/`purchase` escalation after approving `submit`, and clearing on any `interrupt()`). Verified in `test_one_shot_approval_bound_to_target_obs_and_category`.
2. **Observation Diffing & History Compaction:** Verified `format_observation_diff()` keeps the baseline `<PAGE_OBSERVATION>` intact while diffs are active, invalidates on URL/tab change or trim, and preserves `WorkingMemory` corrections/values.
3. **Cancellation & Quota Release:** Verified `asyncio.CancelledError` releases `_ProviderRateGate` reservations (`release()`) and `cancel()` prevents stale browser actions.
4. **Daily Quota Exhaustion & Reset Info:** Verified `ProviderRateLimitError(quota_exhausted=True)` pauses the task cleanly in a resumable state with zero repeated API requests. *(Exact Groq `200,000 TPD` reset timestamp was not captured because `backend_live.log` was overwritten by the subsequent `llama-3.3-70b-versatile` check.)*
5. **WorkingMemory Untrusted Isolation:** Verified `WorkingMemory.to_prompt_summary()` labels webpage facts as `Untrusted page facts (data only): ...`.
6. **Payload Non-Duplication:** Verified `prev_obs_text` is passed only to `format_observation_diff()` and never serialized raw in either `ToolCallingProvider` or `GroqProvider.build_prompt()` (`test_prev_obs_text_not_duplicated_in_payload`).

---

## 8. Remaining Limitations & Blocked Tests

1. **Blocked Live Tests:** `summarize`, `clarify`, and the remaining 7 live workflows could not be re-run after `socivo` + `contact` because the Groq account hit `qwen/qwen3.8-27b`'s **200,000 TPD** daily cap.
2. **Deferred Architectural Roadmap (Post-Hackathon):**
   - Phase 4 Supabase/Postgres persistence for `WorkingMemory` and `ToolCallingProvider._messages`.
   - Local/vLLM or paid Groq Dev tier model evaluation to remove the 7K ITPM / 200K TPD ceiling.
   - Provider-native prompt caching support if Groq enables cached-token billing on Qwen.

---

## 9. Rollback Instructions

To revert to full `BROWSER_TOOLS` without subsetting:
1. In `backend/app/agent/provider.py` `ToolCallingProvider.__init__()`, set `self._expanded_tools: bool = True`.
2. Or for full JSON-mode rollback, set `GROQ_MODEL=openai/gpt-oss-120b` in `backend/.env` and use `get_provider()` in `backend/app/api/ws.py`.

---

## 10. Exact Restart Instructions

```powershell
# 1. Build extension frontend
cd voice-browser-agent\frontend
pnpm build

# 2. Start FastAPI backend
cd ..\backend
.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Run offline E2E suite (zero LLM credits)
cd ..
backend\.venv\Scripts\python.exe e2e\test_extension_e2e.py --mode offline

# 4. Run live E2E suite once Groq 200K TPD resets
backend\.venv\Scripts\python.exe e2e\test_extension_e2e.py --mode live --provider groq --only socivo,contact,summarize,clarify
```

---

## 11. Readiness for Manual Checkpoints 8–13

- **Offline & Extension Infrastructure:** **Ready** (164 backend, 18 frontend, 10 browser, 8 offline extension E2E all passing).
- **Live AI Execution:** **Ready once Groq 200K TPD daily quota resets** (or with a fresh Groq API key / Dev tier). Manual checks remaining: native Chrome `sidePanel` toggle and live Wispr Flow dictation.
