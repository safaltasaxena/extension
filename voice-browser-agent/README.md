# Voice Browser Agent

A general-purpose, voice-controlled browser agent that dynamically understands and interacts with unfamiliar websites.

## Project Status

**Phase 1 complete** — Foundation established. Backend ↔ extension communication verified. No browser task execution yet.

## Project Layout

```
voice-browser-agent/
├── extension/          Chrome MV3 extension
│   ├── manifest.json
│   ├── background/     Service worker (backend WebSocket bridge)
│   ├── content/        Content bridge script
│   ├── sidepanel/      Compiled React side panel (built by Vite)
│   └── shared/         Shared constants
├── frontend/           React + Vite source for the side panel
├── backend/            Python FastAPI backend
│   ├── app/
│   │   ├── api/        REST and WebSocket routes
│   │   ├── agent/      Task schemas and models
│   │   └── services/   Task repository and connection manager
│   └── tests/
├── tests/              E2E and integration tests
└── third_party/        Upstream attribution notices
```

## Setup

### Prerequisites

- Python 3.11+
- Node.js 20+ and pnpm
- Google Chrome (latest)

### Backend

```powershell
cd voice-browser-agent\backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend (side panel)

```powershell
cd voice-browser-agent\frontend
pnpm install
pnpm build
```

The build output goes to `extension/sidepanel/`.

### Load the extension in Chrome

1. Open `chrome://extensions/`.
2. Enable **Developer mode** (top-right toggle).
3. Click **Load unpacked**.
4. Select the `voice-browser-agent/extension/` directory.
5. Click the extension icon in the toolbar, then click **Open side panel**.

## Running Tests

### Backend

```powershell
cd voice-browser-agent\backend
.venv\Scripts\activate
pytest -v
```

### Frontend

```powershell
cd voice-browser-agent\frontend
pnpm test
```

### Automated Extension E2E Suite (One-Command Windows Runner)

Runs Playwright with a persistent Chromium context loading the actual built extension (`extension/`), React side-panel UI, service worker, content scripts, WebSocket, and FastAPI backend:

```powershell
cd voice-browser-agent
backend\.venv\Scripts\python.exe e2e\test_extension_e2e.py --mode offline
```

For budgeted live AI E2E evaluation (uses configured `LLM_PROVIDER` in `backend/.env`):

```powershell
cd voice-browser-agent
backend\.venv\Scripts\python.exe e2e\test_extension_e2e.py --mode live --provider groq --only hi,contact
```

## Third-Party Attribution

See [third_party/NOTICES.md](third_party/NOTICES.md).
