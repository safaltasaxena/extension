"""
FastAPI application entry point for the Voice Browser Agent backend.

Phase 3 additions:
  - Registers the agent_routes router (task control REST endpoints).
  - Loads GEMINI_API_KEY from .env on startup.
  - Logs a warning (not error) if the key is missing (mock mode still works).
"""
import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agent.orchestrator import cancel_active_orchestrators
from app.api.actions import router as actions_router
from app.api.agent_routes import router as agent_router
from app.api.memory_routes import router as memory_router
from app.api.tasks import router as tasks_router
from app.api.ws import router as ws_router
from app.auth.supabase_auth import clear_token_cache, is_production_env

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

def _build_cors_origins() -> tuple[list[str], str | None]:
    raw = os.environ.get("ALLOWED_ORIGINS", "").strip()
    origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    if raw:
        origins = [o.strip() for o in raw.split(",") if o.strip() and o.strip() != "*"]
    ext_id = os.environ.get("EXTENSION_ID", "").strip()
    if ext_id:
        origins.append(f"chrome-extension://{ext_id}")
    allow_regex = r"^chrome-extension://[a-p]{32}$" if (not ext_id) else None
    return origins, allow_regex


_cors_origins, _cors_regex = _build_cors_origins()

@asynccontextmanager
async def lifespan(_app: FastAPI):
    load_dotenv()
    if is_production_env():
        if os.environ.get("MOCK_LLM", "") == "1":
            raise RuntimeError("MOCK_LLM=1 is forbidden in production.")
        if os.environ.get("AUTH_MODE", "").strip().lower() == "disabled":
            raise RuntimeError("AUTH_MODE=disabled is forbidden in production.")
        if not os.environ.get("SUPABASE_URL", "").strip() or not os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip():
            raise RuntimeError("SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY are required in production.")
        if not os.environ.get("ALLOWED_ORIGINS", "").strip():
            logger.warning("ALLOWED_ORIGINS is empty in production; only chrome-extension:// origins will be matched.")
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

    yield

    await cancel_active_orchestrators()
    clear_token_cache()
    logger.info("Voice Browser Agent backend shutting down cleanly.")


app = FastAPI(
    title="Voice Browser Agent",
    version="0.4.0",
    description="Production-ready backend API for the Voice Browser Agent (Phase 4).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_origin_regex=_cors_regex,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

_MAX_BODY_BYTES = 1_048_576  # 1 MB


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > _MAX_BODY_BYTES:
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content={"detail": "Request payload exceeds 1 MB limit."},
        )
    return await call_next(request)


@app.exception_handler(Exception)
async def safe_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled error on %s %s: %s", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal error occurred."},
    )


app.include_router(agent_router)
app.include_router(tasks_router)
app.include_router(memory_router)
app.include_router(ws_router)
app.include_router(actions_router)
