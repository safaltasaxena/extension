# Voice Browser Agent

**Browse the web. Just by speaking.**

[![CI](https://github.com/safaltasaxena/extension/actions/workflows/ci.yml/badge.svg)](https://github.com/safaltasaxena/extension/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Website:** [extension-7g6.pages.dev](https://extension-7g6.pages.dev) · **Download:** [Chrome Extension ZIP](https://extension-7g6.pages.dev/downloads/voice-browser-agent-extension.zip) · **Backend:** `https://extension-u1zs.onrender.com`

---

## Overview

**Voice Browser Agent** is a general-purpose, voice-first Chrome Manifest V3 extension that understands live webpages, navigates across sites, fills forms, summarizes structured content, and pauses for your explicit approval before consequential actions.

Unlike brittle site-specific automation scripts or chatbots that only tell you what to click, Voice Browser Agent inspects the live DOM and heading hierarchy of the active tab, plans actions with native LLM tool calling, verifies each step against post-action browser evidence, and keeps the user in full control with live pause, correction, cancellation, and approval gates.

> Compatibility varies across complex web applications; sites with CAPTCHAs, closed cross-origin iframes, or native OS dialogs are not automated.

---

## Key Capabilities

- **Voice-First & Keyboard Input:** Works with **Wispr Flow** OS-level dictation into the side-panel command box, plus `Enter` to send (`Shift+Enter` for newline).
- **Dynamic Webpage Understanding:** Inspects visible interactive elements (`observation-engine.js`), masks password fields, discovers controls beyond 400 elements on demand (`find_elements`, `get_links`), and extracts structured `h1`–`h4` sections (`read_page`).
- **Navigation & Form Interaction:** Clicks links/buttons, fills text/email inputs, selects dropdowns, toggles checkboxes/radios, and tracks newly opened tabs.
- **Structured Answers:** Renders XSS-safe markdown summaries, lists, and comparison tables in pure JSX.
- **Human-in-the-Loop Control:** Live mid-task corrections, pause/resume, cancellation, and version-bound approval dialogs before consequential actions such as form submissions.
- **Persistent History & Consented Memory:** Syncs conversations, HMAC-attested action receipts, episodic task recall, and optional user-approved preferences via Supabase Auth and PostgreSQL Row-Level Security.
- **Accessibility:** Keyboard-navigable controls, `Escape`-dismissible modals, ARIA status announcements, `prefers-reduced-motion` support, and a persisted high-contrast theme.

---

## Why This Is Real AI Engineering (Not a Prompt Wrapper)

- **Native Tool-Calling Loop (`orchestrator.py`, `provider.py`):** Structured observe → reason → act → verify execution with parallel form-field batching (`temperature=0.0`) and `Guards` / `CompletionDebt` checks that reject unverified `done()` claims.
- **Context & Quota Management (`dom_diff.py`, `tools.py`):** Context-aware tool subsetting (`select_tools_for_context()`), line-level DOM diffing across same-URL turns, and atomic `_ProviderRateGate` token-budget reservation (`reserve` / `commit` / `release`).
- **Deterministic Zero-LLM Memory (`memory_manager.py`):** Explicit memory CRUD and cross-session episodic recall run deterministically without extra LLM calls, enforcing strict provenance isolation so webpage content cannot mutate saved memories.
- **Five-Tier Evaluation Suite:** Separates offline deterministic unit/integration tests, `axe-core` accessibility tests, Playwright DOM regression tests, offline Chromium extension E2E workflows, and controlled live Groq benchmarks.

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

*Wispr Flow operates at the OS input level by dictating text into the focused side-panel command field (not via a custom streaming audio SDK).*

---

## Installation

### For Users (No Local Setup or API Keys Required)

> Distributed as an unpacked Chrome extension ZIP (not currently listed on the Chrome Web Store).

1. Download [voice-browser-agent-extension.zip](https://extension-7g6.pages.dev/downloads/voice-browser-agent-extension.zip).
2. Extract the ZIP archive to a permanent folder on your computer.
3. Open `chrome://extensions` in Google Chrome and enable **Developer mode** (top-right).
4. Click **Load unpacked** and select the extracted folder containing `manifest.json`.
5. Click the **Voice Browser Agent** toolbar icon, sign up or sign in, and start speaking or typing commands.

### For Developers (From Source)

**Prerequisites:** Python 3.12+ (tested on 3.12 & 3.14), Node.js 20+, Google Chrome / Chromium (for browser tests), and a Supabase project.

1. **Clone & configure environment:**
   ```bash
   git clone https://github.com/safaltasaxena/extension.git
   cd extension/voice-browser-agent
   ```
   Copy `.env.example` values to `backend/.env` and `frontend/.env` with your `GROQ_API_KEY`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_PUBLISHABLE_KEY`.

2. **Apply Supabase SQL migration:**
   Run [001_initial_schema.sql](voice-browser-agent/supabase/migrations/001_initial_schema.sql) in the Supabase Dashboard SQL Editor, and configure your redirect URL in **Authentication → URL Configuration**.

3. **Run the backend:**
   ```bash
   cd backend
   python -m venv .venv
   # Activate .venv, then:
   pip install -r requirements.txt
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

4. **Build & load the extension:**
   ```bash
   cd ../frontend
   npm ci
   npm run build
   ```
   Load `voice-browser-agent/extension/` via `chrome://extensions` → **Load unpacked**.

5. **Run offline tests & package ZIP:**
   ```bash
   cd ../backend
   MOCK_LLM=1 pytest tests/ -q

   cd ../frontend
   npx vitest run

   cd ..
   python scripts/package_extension.py
   ```

---

## Example Commands

- **Navigation & Summarization:** `"Open this website's privacy policy and summarize the key data practices."`
- **Form Filling & Approval:** `"Fill First Name with Alice, Email with alice@example.com, and select my preferred country."`
- **Long-Term Memory:** `"Remember that my preferred country is India."` / `"What is my preferred country?"` / `"Forget my preferred country."`
- **Verified Task Recall:** `"Did you successfully submit that form yesterday?"`

---

## Engineering Quality & Documentation

- **[Architecture](docs/ARCHITECTURE.md):** Component responsibilities, observe-act-verify loop, state machine, memory layers, and trade-offs.
- **[Evaluations](docs/EVALUATIONS.md):** Methodology, offline suites, controlled live Groq benchmarks, and known evaluation gaps.
- **[Security](docs/SECURITY.md):** Supabase RLS, WebSocket JWT auth, origin checks, HMAC receipt attestation, prompt-injection boundaries, and permission rationale.
- **[Accessibility](docs/ACCESSIBILITY.md):** Keyboard navigation, `axe-core` tests, high-contrast mode, and Wispr Flow workflow.
- **[Roadmap](docs/ROADMAP.md):** Current limitations and planned improvements.
- **[Contributing](CONTRIBUTING.md)** & **[Third-Party Notices](THIRD_PARTY_NOTICES.md)**.

### Optional Product Screenshots to Capture
To add visual screenshots under `docs/assets/` before sharing publicly, capture sanitized views (no personal emails or tokens) of:
1. Side panel connected on a public website showing structured summarization.
2. Multi-field form fill with the explicit **Approve / Reject** gate.
3. **History** drawer and **Memory & Accessibility Settings** modal (including high-contrast mode).

---

## Technology Stack

| Layer | Technology | Role |
|---|---|---|
| Extension UI | React 18, Vite 5, Chrome MV3 | Side-panel UI, content scripts, and service worker |
| Voice Input | Wispr Flow | OS-level speech dictation into the command input |
| Backend | Python, FastAPI, Uvicorn | WebSocket/REST API, agent orchestrator, rate limiting |
| LLM Inference | Groq (`qwen/qwen3.8-27b`) | Native tool calling and multi-turn reasoning |
| Auth & Database | Supabase Auth & PostgreSQL (RLS) | User isolation, conversation history, receipts, memories |
| Hosting & CI | Render, Cloudflare Pages, GitHub Actions | Hosted API, static landing/ZIP distribution, automated CI |
| Testing | Pytest, Vitest, `axe-core`, Playwright | Unit, integration, accessibility, and Chromium E2E checks |

---

## Repository Structure

```text
.
├── .github/workflows/ci.yml              # GitHub Actions CI (backend, frontend, axe-core, browser E2E, secret scan)
├── docs/                                 # Architecture, security, accessibility, evaluations, roadmap
├── third_party/kiki-oss-audit/           # Upstream MIT source archive & license
├── README.md
├── CONTRIBUTING.md
├── THIRD_PARTY_NOTICES.md
└── voice-browser-agent/
    ├── backend/                          # FastAPI app, agent orchestrator, Supabase store, Pytest suite
    ├── frontend/                         # React + Vite side-panel source, Vitest + axe-core tests
    ├── extension/                        # Chrome MV3 manifest, service worker, content scripts, built sidepanel/
    ├── landing/                          # Cloudflare Pages site, auth/confirm.html, downloads/*.zip
    ├── e2e/                              # Playwright + Chromium extension E2E harness
    ├── scripts/                          # Extension ZIP packager & local verification script
    └── supabase/migrations/              # PostgreSQL schema, constraints, grants, and RLS policies
```

---

## Known Limitations

- Free-tier Groq limits (`7,000` ITPM / `200,000` TPD) require pacing and can pause execution when daily quota is exhausted.
- Free-tier Render instances spin down after inactivity (`15–45s` cold-start wakeup).
- Runtime task state and rate limiting are in-memory (single-instance deployment).
- Automated `axe-core` tests run in `jsdom` without computed CSS contrast; full Chrome contrast audits remain manual.
- Distributed as an unpacked Chrome extension ZIP rather than via the Chrome Web Store.

---

## License

Original project code is licensed under the [MIT License](LICENSE). Third-party components and their respective MIT and Apache-2.0 notices are documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
