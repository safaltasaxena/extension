# Roadmap & Known Limitations

## Implemented Capabilities (Hackathon MVP)

The current submission validates the core interaction model: users can speak naturally to understand and operate websites while retaining control, visibility, and personalization.

- Voice-first browser interaction via **Wispr Flow** dictation into the Chrome MV3 side panel (`Enter` to send, `Shift+Enter` for newline).
- General-purpose DOM inspection (`observation-engine.js`) with `ref`-only target resolution, password masking, and on-demand discovery beyond 400 elements.
- Contextual webpage intelligence (`read_page` `h1`–`h4` sections, `get_links`, `find_elements`, structured markdown answers).
- Native LLM tool calling (`qwen/qwen3.8-27b` on Groq) with multi-action parallel form-field batching.
- Interruptible execution: pause, resume, stop/cancel, clarification routing, live corrections, and version-bound consequential action approvals.
- Zero-LLM deterministic semantic and episodic memory, persistent conversation history, and HMAC-attested action receipts.
- Supabase Auth + PostgreSQL Row-Level Security (RLS) account isolation, tested prompt-injection/memory-poisoning defenses, and `axe-core` + high-contrast accessibility controls.
- Automated offline backend (`182`), frontend (`25`), browser regression (`10`), and offline extension E2E (`9`) suites, GitHub Actions CI, and hosted Render + Cloudflare Pages deployment.

## Current Limitations

- **LLM Latency & Provider Quotas:** Free-tier Groq limits (`7,000` ITPM, `200,000` TPD on `qwen/qwen3.8-27b`) require rate pacing and can pause execution when daily quota is exhausted.
- **Input-Token Consumption:** Complex pages still consume ~3,400–5,000 input tokens across a 2-turn task.
- **Batching Consistency:** Single-turn parallel tool calling (`temperature=0.0`) works reliably on standard forms, though multi-step dynamic SPAs may still execute sequentially.
- **Render Cold Starts & Single-Instance State:** Free-tier Render instances spin down after inactivity (`15–45s` wakeup), and active orchestrator state / per-user rate limiters are instance-local.
- **Website Generalization Limits:** Cannot bypass CAPTCHAs, cross-origin closed iframes, Shadow DOM boundaries where restricted, or native OS file-picker dialogs.
- **Unpacked Distribution:** Currently distributed as an unpacked Chrome extension ZIP rather than via the Chrome Web Store.
- **Accessibility Testing Scope:** Automated `axe-core` tests run in `jsdom` with `color-contrast` disabled; full screen-reader and contrast audits in live Chrome remain manual.

## Future Implementations *(Planned — Not Yet Implemented)*

### Performance and Inference Economics
- Lower end-to-end task latency.
- Further context and token optimization.
- Model routing based on task complexity.
- Provider fallback and smaller local models where practical.
- Improved caching and inference efficiency.

### Browser Intelligence
- Hybrid DOM and visual understanding.
- Improved support for complex dynamic websites.
- Better iframe, Shadow DOM, and canvas-based interaction where currently limited.
- More robust multi-tab workflows.
- Improved recovery from mid-task webpage changes.

### Voice Experience
- More seamless hands-free voice interaction.
- Multilingual and Indian regional-language support.
- Alternative speech provider support.
- Improved hands-free interruption and correction.

### Memory and Personalization
- More advanced preference retrieval.
- Optional reusable workflow templates.
- Granular user-controlled memory retention.
- Improved personalization without unnecessary inference costs.

### Security and Reliability
- Expanded adversarial evaluation coverage.
- Stronger prompt-injection defenses.
- Larger real-world website compatibility benchmark.
- More comprehensive action verification.
- Independent accessibility and security assessments.

### Production and Distribution
- Chrome Web Store publication.
- Cross-browser compatibility.
- Horizontally scalable infrastructure (externalized task/rate state).
- Improved provider failure recovery.
- Optional self-hosted deployment and sustainable usage/pricing models.
