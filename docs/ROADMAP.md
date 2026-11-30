# Roadmap & Known Limitations

## Implemented Capabilities

- Natural-language browser control via Chrome Manifest V3 side panel (compatible with Wispr Flow dictation and keyboard entry).
- Dynamic DOM inspection (`observation-engine.js`) with `ref`-only target resolution, password masking, and on-demand discovery beyond 400 elements.
- Native LLM tool calling (`qwen/qwen3.8-27b` on Groq) with parallel form-field batching, structured heading extraction (`read_page`), and structured markdown answers (`done`).
- Human-in-the-loop controls: mid-task corrections, pause/resume, cancellation, and version-bound consequential action approvals.
- Supabase Auth + PostgreSQL Row-Level Security for persistent conversations, HMAC-attested action receipts, and consent-based semantic memory.
- Automated offline backend, frontend, accessibility (`axe-core`), and Chromium extension E2E test suites, plus GitHub Actions CI.

## Current Limitations

- **LLM Latency & Provider Quotas:** Free-tier Groq limits (`7,000` ITPM, `200,000` TPD on `qwen/qwen3.8-27b`) require rate pacing and can pause execution when daily quota is exhausted.
- **Input-Token Consumption:** Complex pages still consume ~3,400–5,000 input tokens across a 2-turn task.
- **Batching Consistency:** Single-turn parallel tool calling (`temperature=0.0`) works reliably on standard forms, though multi-step dynamic SPAs may still execute sequentially.
- **Render Cold Starts & Single-Instance State:** Free-tier Render instances spin down after inactivity (15–45s wakeup), and active orchestrator state / per-user rate limiters are instance-local.
- **Website Generalization Limits:** Cannot bypass CAPTCHAs, cross-origin closed iframes, or native OS file-picker dialogs.
- **Unpacked Distribution:** Currently distributed as an unpacked Chrome extension ZIP rather than via the Chrome Web Store.
- **Accessibility Testing Scope:** Automated `axe-core` checks run in `jsdom` with `color-contrast` disabled; full screen-reader and contrast audits in live Chrome remain manual.

## Near-Term Improvements

- **Lower Latency & Token Efficiency:** Further compact schema/observation framing and adaptive DOM diff thresholds for SPAs.
- **Expanded Website Evaluations:** Automated live benchmarks across a broader set of unseen public sites and multi-tab workflows.
- **Chrome Web Store Publication:** Submit the packaged MV3 extension for Chrome Web Store review to replace Developer Mode unpacked loading.
- **Full Live Accessibility Audit:** Run `axe-core` inside real headless/headed Chrome against rendered CSS and complete NVDA/VoiceOver manual passes.

## Longer-Term Opportunities

- **Multi-Instance Task State:** Externalize active orchestrator state and rate limiting to support horizontal backend scaling.
- **Interrupted-Task Checkpointing:** Safe user-confirmed step resumption across backend restarts without replaying consequential actions.
- **Optional Local / Edge Inference:** Configurable local model adapters for privacy-sensitive offline workflows.
