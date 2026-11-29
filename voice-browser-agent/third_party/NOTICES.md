# Third-Party Notices

This project incorporates code derived from the following open-source repositories.

---

## kiki-group/kiki-oss

**Repository:** https://github.com/kiki-group/kiki-oss  
**Commit:** bfb415f8502a60f385251b447a17338feae44d83  
**Date:** 2026-04-18  
**License:** MIT  

```
MIT License

Copyright (c) 2025-2026 Kiki Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

**Files adapted in this project:**

| Upstream file | Our file | Adaptations |
|---|---|---|
| `extension/background/service-worker.js` | `extension/background/service-worker.js` | Removed direct LLM calls, Deepgram/offscreen audio, Kiki state machine. Added backend WebSocket bridge, heartbeat, side-panel integration. Phase 2: added DIAG_OBSERVE and DIAG_EXECUTE handlers. |
| `extension/content/content-script.js` | `extension/content/content-bridge.js` | Removed Kiki overlay, chat window, wake-word, state machine. Retained double-init guard and message routing pattern. Phase 2: added OBSERVE, EXECUTE_ACTION, CANCEL_ACTIONS message routing. |
| `extension/content/accessibility-tree.js` | `extension/content/observation-engine.js` | Namespace: `__vba.observation` (was `__kiki.tree`). Adapted extractSnapshot, element mapping, scroll-position collection. Added password masking, disabled/readonly/hidden state extraction, contenteditable detection. |
| `extension/content/action-executors.js` | `extension/content/action-executors.js` | Namespace: `__vba.executors` (was `__kiki.executors`). References `__vba.observation`. Restricted resolveTarget to ref-only (no arbitrary selectors). Added executeCheck/executeUncheck/executeExtract. Blocked javascript:/data:/vbscript: navigation schemes. |
| `extension/content/action-dispatcher.js` | `extension/content/action-dispatch.js` | Namespace: `__vba.dispatcher` (was `__kiki.dispatcher`). Added typed action schema validation, observation ID staleness check, cancellation token, structured verification (value/state/option checks). |
| `extension/content/safety-gate.js` | Not used in Phase 2 | Approval gate deferred to Phase 3. |
| `extension/manifest.json` | `extension/manifest.json` | Restructured for side panel API, reduced permissions, removed offscreen/Kiki-specific entries. Phase 2: added content script entries for observation engine, action executors and action dispatch. |

**Audit workspace:** `third_party/kiki-oss-audit/` contains the retrieved upstream files at the recorded commit.

---

## nanobrowser/nanobrowser

**Repository:** https://github.com/nanobrowser/nanobrowser  
**Commit:** f24c0cb  
**License:** Apache-2.0  

**Files adapted in this project:**

| Upstream file | Our file | Adaptations |
|---|---|---|
| `src/agent/guards.ts` | `backend/app/agent/guards.py` | Ported `Guards` & `action_signature` to Python for loop/no-effect detection. |
| `src/agent/completion.ts` | `backend/app/agent/completion.py` | Ported `CompletionDebt` (`creates_debt`, `clears_debt`, `refusal_reason`) to Python. |
| `src/browser-control/core/perception/diff.ts`, `src/agent/elision.ts` | `backend/app/agent/dom_diff.py` | Ported line-level DOM diffing (`format_observation_diff`) and turn elision. |
| `src/llm/limiter.ts`, `src/agent/run.ts` | `backend/app/agent/provider.py` | Adapted shared rate-limit gate (`_ProviderRateGate`) and reasoning-effort fallback (`_reasoning_dropped`). |
| `src/browser-control/core/interaction/evidence.ts` | `extension/content/action-dispatch.js`, `extension/background/service-worker.js` | Adapted adaptive 1.5s settle, effect detection (`effect.verdict`), and `waitForTabLoad` navigation readiness. |
| `src/side-panel/client.ts` | `frontend/src/components/AgentPanel.jsx`, `backend/app/api/agent_routes.py` | Adapted `since_seq` event replay and authoritative task restoration (`/tasks/active`). |

---

## microsoft/playwright

**Repository:** https://github.com/microsoft/playwright  
**License:** Apache License 2.0  
**Use:** Browser E2E testing infrastructure (future phases). No source code copied.

---
