"""
FastAPI application entry point for the Voice Browser Agent backend.

Phase 3 additions:
  - Registers the agent_routes router (task control REST endpoints).
  - Loads GEMINI_API_KEY from .env on startup.
  - Logs a warning (not error) if the key is missing (mock mode still works).
"""
import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.actions import router as actions_router
from app.api.agent_routes import router as agent_router
from app.api.tasks import router as tasks_router
from app.api.ws import router as ws_router

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("vba")

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Voice Browser Agent",
    version="0.3.0",
    description="Backend API for the voice-controlled browser agent (Phase 3).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(agent_router)
app.include_router(tasks_router)
app.include_router(ws_router)
app.include_router(actions_router)


@app.on_event("startup")
async def on_startup() -> None:
    load_dotenv()
    provider = os.environ.get("LLM_PROVIDER", "groq").strip().lower()
    if provider == "groq":
        model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
        key_present = bool(os.environ.get("GROQ_API_KEY", ""))
        key_name = "GROQ_API_KEY"
    elif provider == "gemini":
        model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        key_present = bool(os.environ.get("GEMINI_API_KEY", ""))
        key_name = "GEMINI_API_KEY"
    else:
        model = "<unknown>"
        key_present = False
        key_name = "API_KEY"

    if key_present:
        logger.info(
            "Voice Browser Agent backend started (provider=%s, model=%s, key present).",
            provider, model,
        )
    else:
        logger.warning(
            "Voice Browser Agent backend started — provider=%s model=%s, %s not set. "
            "Set MOCK_LLM=1 for offline mock mode.",
            provider, model, key_name,
        )


@app.on_event("shutdown")
async def on_shutdown() -> None:
    logger.info("Voice Browser Agent backend shutting down.")
