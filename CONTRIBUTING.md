# Contributing to Voice Browser Agent

Thank you for your interest in contributing to **Voice Browser Agent**.

## Repository Layout

- `voice-browser-agent/backend/` — Python FastAPI backend, agent orchestrator, native tool-calling provider, Supabase auth/persistence, and Pytest suite.
- `voice-browser-agent/frontend/` — React + Vite side-panel UI, Vitest unit tests, and `axe-core` accessibility tests.
- `voice-browser-agent/extension/` — Chrome Manifest V3 extension (`manifest.json`, service worker, content scripts, and built `sidepanel/`).
- `voice-browser-agent/landing/` — Static Cloudflare Pages product site, confirmation page, and downloadable ZIP.
- `voice-browser-agent/supabase/` — Version-controlled PostgreSQL migrations with Row-Level Security.
- `docs/` — Architecture, security, accessibility, evaluation, and roadmap documentation.

## Developer Setup

1. **Backend:**
   ```bash
   cd voice-browser-agent/backend
   python -m venv .venv
   # Activate venv, then:
   pip install -r requirements.txt
   ```
2. **Frontend:**
   ```bash
   cd voice-browser-agent/frontend
   npm ci
   ```
3. **Environment Variables:**
   Copy `voice-browser-agent/.env.example` to `voice-browser-agent/backend/.env` and `voice-browser-agent/frontend/.env` as needed. **Never commit `.env` files or real credentials.**

## Running Tests Before Submitting a PR

Run the offline verification suites (no live API keys required):

```bash
# Backend unit & integration tests
cd voice-browser-agent/backend
MOCK_LLM=1 pytest tests/ -q

# Frontend unit & axe-core accessibility tests + production build
cd ../frontend
npx vitest run
npm run build
```

If you have Playwright and Chromium installed, also run:

```bash
cd voice-browser-agent
python test_phase2.py
python e2e/test_extension_e2e.py --mode offline --skip-build
```

## Coding & Security Conventions

- Keep website interaction **generic** — never hardcode site-specific selectors or workflows.
- Preserve existing approval, version-binding, and `ref`-only action execution boundaries.
- Never log or persist passwords, OTPs, tokens, payment credentials, or raw DOM snapshots.
- Any change to UI controls must pass `frontend/src/accessibility.test.jsx` (`axe-core`) and preserve keyboard navigation.
- Include targeted offline tests for all bug fixes and new behaviors.
