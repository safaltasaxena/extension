# Evaluations & Benchmarks

## 1. Evaluation Methodology

Testing is separated into five distinct tiers so mocked offline checks are never confused with live LLM intelligence or manual production acceptance:

1. **Backend Offline Unit & Integration (`pytest tests/ -q`):** Deterministic tests covering tool-call pairing, guards, completion debt, DOM diffing, rate gating, session receipts, JWT auth, two-user REST/WS isolation, memory CRUD, prompt-injection rejection, and message persistence (`MOCK_LLM=1`).
2. **Frontend Unit & Accessibility (`npx vitest run`):** React Testing Library + `axe-core` tests covering command input (`Enter`, `Shift+Enter`, `Ctrl+Enter`, IME), `AgentPanel` state/approval/restart recovery, `ConnectionStatus`, `AuthScreen`, `HistoryDrawer`, and `MemorySettingsModal`.
3. **Browser Content-Script Regression (`test_phase2.py`):** Playwright against local HTML fixtures (`extension/test-fixtures/fixture-a` through `fixture-f`) verifying DOM extraction, password masking, stale-ref rejection, SPA navigation, and adversarial text observation.
4. **Offline Extension End-to-End (`e2e/test_extension_e2e.py --mode offline`):** Real Chromium loading the built MV3 extension, communicating via WebSocket/REST with a scripted mock FastAPI backend across 9 end-to-end workflows (`CP1`–`CP12`, `CP-B`).
5. **Controlled Live Groq Benchmarks (`e2e/test_extension_e2e.py --mode live`):** Real `qwen/qwen3.8-27b` inference measuring actual input/output tokens, request counts, action counts, and wall-clock latency.

---

## 2. Current Verification Status

> Run the offline suites in Section 5 after repository cleanup to observe the current post-Phase 5 counts.

### Offline Suites (Last Verified in Phase 4 Fix Sprint / CI Fixes)
| Suite | Command | Last Observed Result | Notes |
|---|---|---|---|
| Backend Offline (`pytest`) | `MOCK_LLM=1 pytest tests/ -q` | **182 passed** (local full venv; `181 passed, 1 skipped` when `playwright` omitted) | Includes Phase 3 (`171`), Phase 4 auth/memory/RLS (`6`), Phase 4 fix sprint (`5`). |
| Frontend + `axe-core` | `npx vitest run` | **25 passed** (4 test files) | `color-contrast` disabled in `jsdom`; tested in live Chrome manually. |
| Browser Content-Script | `python test_phase2.py` | **10 passed, 0 failed** | Runs against local `extension/test-fixtures/*.html`. |
| Offline Extension E2E | `python e2e/test_extension_e2e.py --mode offline --skip-build` | **9 passed, 0 failed** | Covers `CP1`, `CP2+11`, `CP3`, `CP4+6+7`, `CP5`, `CP8`, `CP9+10`, `CP12`, `CP-B`. |

### Live Provider Benchmark (Phase 3 Baseline — `qwen/qwen3.8-27b` on Groq)
Measured with `temperature=0.0` and parallel-tool-call batching against local HTML fixtures and `socivo.co.uk`:

| Benchmark Case | Status | Input Tokens | Output Tokens | Total Tokens | LLM Requests | Actions | Wall Time |
|---|---|---:|---:|---:|---:|---:|---:|
| `socivo` (Privacy navigation) | `completed` | 5,012 | 93 | 5,105 | 2 | 1 | 6.4s |
| `contact` (4-field form batch) | `completed` | 4,144 | 239 | 4,383 | 2 | 4 | 34.0s* |
| `summarize` (Page summary) | `completed` | 3,431 | 164 | 3,595 | 2 | 1 | 2.7s |

*\*Includes 25s harness pacing delay for Groq's 7,000 ITPM free-tier limit.*

### Token-Efficiency Instrumentation (Phase 3)
- Dynamic tool subsetting (`select_tools_for_context()`) + compressed `_build_tool_system_prompt()` reduced schema + prompt characters by **49.3%** on navigation turns and **30.6%** on form turns offline, translating to **12.5%–19.3%** lower live cumulative input tokens on `socivo` and `contact.html`.

---

## 3. Manual Production Acceptance Status

- **Completed (Local + Supabase):** Registration, login, session restoration, logout, browser navigation/execution, conversation CRUD, task/receipt persistence, episodic recall, Wispr Flow dictation, keyboard navigation, Escape modal dismissal, approval/rejection/cancellation, and structured answers.
- **Pending Final Production Acceptance (Step 11):** Full end-to-end walkthrough against the hosted Render (`https://extension-u1zs.onrender.com`) + Cloudflare Pages (`https://extension-7g6.pages.dev`) deployment with two confirmed accounts and final video recording.

---

## 4. Known Evaluation Gaps

- Live Groq evaluations cover a controlled 3-case smoke subset due to free-tier `200,000` TPD limits; exhaustive cross-site compatibility is not claimed.
- Two-account live Supabase isolation tests await administrative creation of the second confirmed test account (after hitting Supabase's signup email rate limit).
- Automated `axe-core` tests run in `jsdom` without computed CSS color contrast.
