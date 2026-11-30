# Third-Party Notices

This project incorporates code derived from the following open-source repositories.

---

## kiki-group/kiki-oss

- **Repository:** https://github.com/kiki-group/kiki-oss
- **Commit:** `bfb415f8502a60f385251b447a17338feae44d83`
- **License:** MIT (full license text preserved in [third_party/kiki-oss-audit/LICENSE](third_party/kiki-oss-audit/LICENSE))
- **Audit Workspace:** [third_party/kiki-oss-audit/](third_party/kiki-oss-audit/)

| Upstream File | Project File | Adaptations |
|---|---|---|
| `extension/background/service-worker.js` | `voice-browser-agent/extension/background/service-worker.js` | Replaced direct LLM/Deepgram audio calls with FastAPI WebSocket bridge, heartbeat, side-panel integration, and `AUTH` handshake. |
| `extension/content/content-script.js` | `voice-browser-agent/extension/content/content-bridge.js` | Removed overlay/wake-word UI; retained double-init guard and `OBSERVE`, `EXECUTE_ACTION`, `CANCEL_ACTIONS` routing. |
| `extension/content/accessibility-tree.js` | `voice-browser-agent/extension/content/observation-engine.js` | Renamed namespace to `__vba.observation`; added password masking, state extraction, and `discoverInteractiveElements()` beyond 400 elements. |
| `extension/content/action-executors.js` | `voice-browser-agent/extension/content/action-executors.js` | Renamed namespace to `__vba.executors`; restricted target resolution to `ref`-only; added heading-structured `read_page` and scheme blocking (`javascript:`, `data:`, `vbscript:`). |
| `extension/content/action-dispatcher.js` | `voice-browser-agent/extension/content/action-dispatch.js` | Renamed namespace to `__vba.dispatcher`; added typed action schema validation, observation staleness checks, and structured post-action verification. |
| `extension/manifest.json` | `voice-browser-agent/extension/manifest.json` | Restructured for Chrome Side Panel API and least-privilege MV3 permissions. |

---

## nanobrowser/nanobrowser

- **Repository:** https://github.com/nanobrowser/nanobrowser
- **Commit:** `f24c0cb`
- **License:** Apache-2.0

| Upstream File | Project File | Adaptations |
|---|---|---|
| `src/agent/guards.ts` | `voice-browser-agent/backend/app/agent/guards.py` | Ported `Guards` & `action_signature` to Python for loop and no-effect detection. |
| `src/agent/completion.ts` | `voice-browser-agent/backend/app/agent/completion.py` | Ported `CompletionDebt` (`creates_debt`, `clears_debt`, `refusal_reason`) to Python. |
| `src/browser-control/core/perception/diff.ts`, `src/agent/elision.ts` | `voice-browser-agent/backend/app/agent/dom_diff.py` | Ported line-level DOM diffing (`format_observation_diff`) and turn elision. |
| `src/llm/limiter.ts`, `src/agent/run.ts` | `voice-browser-agent/backend/app/agent/provider.py` | Adapted shared rate-limit gate (`_ProviderRateGate`) and reasoning-effort fallback. |
| `src/browser-control/core/interaction/evidence.ts` | `voice-browser-agent/extension/content/action-dispatch.js`, `service-worker.js` | Adapted adaptive settle, effect detection (`effect.verdict`), and `waitForTabLoad`. |
| `src/side-panel/client.ts` | `voice-browser-agent/frontend/src/components/AgentPanel.jsx`, `backend/app/api/agent_routes.py` | Adapted `since_seq` event replay and authoritative task restoration (`/tasks/active`). |

---

## microsoft/playwright

- **Repository:** https://github.com/microsoft/playwright
- **License:** Apache-2.0
- **Use:** Browser regression and end-to-end extension testing infrastructure (`test_phase2.py`, `e2e/test_extension_e2e.py`). No source code copied.
