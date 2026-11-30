"""
WebSocket route for real-time task event delivery.

Phase 3 additions:
  - SUBMIT_COMMAND now creates an AgentTaskState and starts the orchestrator loop.
  - OBSERVATION_RESPONSE routed to orchestrator.on_observation_received().
  - ACTION_RESPONSE routed to orchestrator.on_action_result_received().
  - AGENT_OBSERVE / AGENT_EXECUTE are relayed to the extension (service worker picks up).
  - User messages (TASK_MESSAGE), pause/resume/cancel/approval still go through REST.

Protocol (client → server):
  { "type": "SUBMIT_COMMAND", "command": "...", "tabId": ..., "url": "...", "title": "..." }
  { "type": "PING" }
  { "type": "OBSERVATION_RESPONSE", "task_id": "...", "task_version": ..., ... }
  { "type": "ACTION_RESPONSE", "task_id": "...", "task_version": ..., "result": {...} }

Protocol (server → client / broadcast):
  Task events: TASK_RUNNING, TASK_PROGRESS, TASK_QUESTION, TASK_APPROVAL_REQUIRED,
               TASK_PAUSED, TASK_COMPLETED, TASK_FAILED, TASK_CANCELLED, TASK_WARNING
  Agent requests: AGENT_OBSERVE, AGENT_EXECUTE
  { "type": "PONG" }
  { "type": "ERROR", "message": "..." }
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.agent.agent_state_store import AgentStateStore, get_agent_state_store
from app.agent.memory_manager import (
    build_relevant_memory_context,
    check_missing_personal_preference_for_browser_task,
    handle_explicit_memory_command,
)
from app.agent.models import CreateTaskRequest, TaskEvent, TaskStatus
from app.agent.observation import ActionResult, ActionStatus, ActionType, ObservationResponse
from app.agent.orchestrator import (
    Orchestrator,
    cancel_active_orchestrators,
    get_active_orchestrator,
    get_orchestrator,
)
from app.agent.provider import create_task_provider, get_provider
from app.agent.session_receipts import SessionReceiptStore
from app.agent.task_state import AgentTaskState
from app.auth.supabase_auth import (
    _OFFLINE_DEFAULT_USER_ID,
    AuthUser,
    is_auth_required,
    is_production_env,
    verify_access_token,
)
from app.services.connection_manager import (
    ConnectionManager,
    UserScopedConnectionManager,
    get_connection_manager,
)
from app.services.rate_limiter import get_user_rate_limiter
from app.services.supabase_store import get_persistence_store
from app.services.task_repository import TaskRepository, get_task_repository

logger = logging.getLogger("vba.ws")
router = APIRouter()

_AUTH_TIMEOUT_SECONDS = 10.0
_MAX_WS_MESSAGE_BYTES = 262_144  # 256 KB
_USER_SESSION_STORES: dict[str, SessionReceiptStore] = {}


def _get_user_session_store(user_id: str) -> SessionReceiptStore:
    store = _USER_SESSION_STORES.get(user_id)
    if store is None:
        store = SessionReceiptStore()
        _USER_SESSION_STORES[user_id] = store
    return store


def _is_ws_origin_allowed(ws: WebSocket) -> bool:
    """Validate WebSocket Origin header against ALLOWED_ORIGINS when configured."""
    raw_allowed = os.environ.get("ALLOWED_ORIGINS", "").strip()
    if not raw_allowed and not is_production_env():
        return True
    origin = (ws.headers.get("origin") or "").strip()
    if not origin:
        return not is_production_env()
    allowed = [o.strip() for o in raw_allowed.split(",") if o.strip()]
    if "*" in allowed and not is_production_env():
        return True
    for pattern in allowed:
        if pattern == origin:
            return True
        if pattern.endswith("*") and origin.startswith(pattern[:-1]):
            return True
    # Allow Chrome extension origins consistently with main.py CORS policy
    ext_id = os.environ.get("EXTENSION_ID", "").strip()
    if ext_id and origin == f"chrome-extension://{ext_id}":
        return True
    if not ext_id and re.match(r"^chrome-extension://[a-p]{32}$", origin):
        return True
    if origin.startswith("chrome-extension://") and "chrome-extension://*" in allowed:
        return True
    return False


@router.websocket("/ws")
async def websocket_endpoint(
    ws: WebSocket,
    manager: ConnectionManager = Depends(get_connection_manager),
    repo: TaskRepository = Depends(get_task_repository),
    agent_store: AgentStateStore = Depends(get_agent_state_store),
) -> None:
    """
    Main WebSocket endpoint for the Voice Browser Agent extension.

    Requires initial `{ "type": "AUTH", "token": "<jwt>" }` handshake when
    authentication is enabled. No credentials are ever passed in URLs or logged.
    """
    if not _is_ws_origin_allowed(ws):
        await ws.close(code=4403)
        return

    await manager.connect(ws)
    auth_required = is_auth_required()
    ws_user: AuthUser | None = None
    if not auth_required:
        ws_user = AuthUser(
            user_id=_OFFLINE_DEFAULT_USER_ID,
            email="offline@local.test",
            access_token="",
            exp=int(time.time()) + 86400,
        )
        manager.bind_user(ws, ws_user.user_id)

    authenticated = not auth_required

    try:
        while True:
            if not authenticated:
                try:
                    raw = await asyncio.wait_for(ws.receive_text(), timeout=_AUTH_TIMEOUT_SECONDS)
                except asyncio.TimeoutError:
                    await ws.send_text(json.dumps({
                        "type": "ERROR",
                        "code": "AUTH_TIMEOUT",
                        "message": "Authentication timed out.",
                    }))
                    await ws.close(code=4401)
                    return
            else:
                raw = await ws.receive_text()

            if len(raw.encode("utf-8")) > _MAX_WS_MESSAGE_BYTES:
                await ws.send_text(json.dumps({
                    "type": "ERROR",
                    "code": "MESSAGE_TOO_LARGE",
                    "message": "WebSocket message exceeds size limit.",
                }))
                continue

            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_text(json.dumps({"type": "ERROR", "message": "Invalid JSON."}))
                continue

            msg_type = msg.get("type")

            if msg_type == "PING":
                await ws.send_text(json.dumps({"type": "PONG"}))
                continue

            if msg_type in ("AUTH", "AUTH_REFRESH"):
                token = str(msg.get("token") or "").strip()
                try:
                    verified = await verify_access_token(token)
                except ValueError as exc:
                    await ws.send_text(json.dumps({
                        "type": "ERROR",
                        "code": "AUTH_INVALID",
                        "message": str(exc),
                    }))
                    if not authenticated:
                        await ws.close(code=4401)
                        return
                    continue
                ws_user = verified
                authenticated = True
                manager.bind_user(ws, ws_user.user_id)
                await ws.send_text(json.dumps({
                    "type": "AUTH_OK",
                    "user_id": ws_user.user_id,
                    "email": ws_user.email,
                }))
                continue

            if not authenticated or ws_user is None:
                await ws.send_text(json.dumps({
                    "type": "ERROR",
                    "code": "AUTH_REQUIRED",
                    "message": "Authentication required before sending commands.",
                }))
                await ws.close(code=4401)
                return

            if auth_required and int(time.time()) >= ws_user.exp:
                await ws.send_text(json.dumps({
                    "type": "ERROR",
                    "code": "AUTH_EXPIRED",
                    "message": "Session expired. Please refresh authentication or sign in again.",
                }))
                continue

            session_store = _get_user_session_store(ws_user.user_id)
            scoped_manager = UserScopedConnectionManager(manager, ws_user.user_id)

            if msg_type == "SUBMIT_COMMAND":
                await _handle_submit_command(
                    msg, ws, scoped_manager, repo, agent_store, session_store, ws_user
                )

            elif msg_type == "OBSERVATION_RESPONSE":
                await _handle_observation_response(msg, scoped_manager, agent_store, ws_user)

            elif msg_type == "ACTION_RESPONSE":
                await _handle_action_response(msg, scoped_manager, agent_store, ws_user)

            elif msg_type in ("REQUEST_OBSERVATION", "REQUEST_ACTION"):
                # Diagnostic relay (Phase 2 diag panel), scoped to same user.
                await scoped_manager.broadcast(msg)

            else:
                await ws.send_text(json.dumps({
                    "type": "ERROR",
                    "message": f"Unknown message type: {msg_type!r}",
                }))

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected normally.")
    except Exception as exc:
        logger.exception("Unexpected WebSocket error: %s", type(exc).__name__)
    finally:
        manager.disconnect(ws)


_CONVERSATIONAL_RE = re.compile(
    r"^\s*(?:(?:hi|hello|hey|good\s+(?:morning|afternoon|evening)|thanks|thank\s+you)"
    r"(?:[\s,!.]*(?:who\s+are\s+you|what\s+can\s+you\s+do|how\s+can\s+you\s+help|help))?"
    r"|who\s+are\s+you|what\s+can\s+you\s+do|how\s+can\s+you\s+help|help)\s*[!?.]*\s*$",
    re.IGNORECASE,
)


def _is_conversational_only(command: str) -> bool:
    return bool(_CONVERSATIONAL_RE.match(command or ""))


_ACTION_SIGNALS: dict[str, int] = {
    "click": 3, "tap": 3, "press": 3, "submit": 3, "fill": 3,
    "type": 3, "select": 2, "check": 2, "uncheck": 2, "toggle": 2,
    "scroll": 2, "navigate": 2, "go to": 2, "open": 2, "visit": 2,
    "download": 2, "upload": 2, "sign in": 2, "log in": 2,
    "enter": 1, "find": 1,
}

_INFO_SIGNALS: dict[str, int] = {
    "what is": 3, "what are": 3, "how do": 3, "how does": 3,
    "where is": 3, "where can": 3, "tell me": 3, "explain": 3,
    "summarize": 3, "summary": 3, "describe": 3, "read": 2,
    "list": 2, "which": 2, "who": 2, "when": 2, "why": 2,
    "latest": 2, "faq": 2, "headings": 2,
}

_PREV_TASK_SIGNALS: dict[str, int] = {
    "did you": 3, "have you": 3, "was it": 2, "what did": 3,
    "result of": 2, "previous": 2, "last task": 3, "earlier": 2,
    "already": 2, "just filled": 3, "just submitted": 3,
}

_HYPOTHETICAL_RE = re.compile(
    r"\bwhat\s+(?:happens|would\s+happen)\s+if\b[^?.!]*",
    re.IGNORECASE,
)
_NEGATED_ACTION_RE = re.compile(
    r"\b(?:don'?t|do\s+not|never|without)\s+(?:click|submit|press|fill|open|navigate|send)\b(?:\s+\w+){0,3}",
    re.IGNORECASE,
)


def score_intent(command: str) -> str:
    """
    Advisory intent scorer (zero extra LLM calls).
    Returns 'conversational', 'information', 'previous_task', or 'action'.
    Uses word boundaries and suppresses negated/hypothetical action verbs.
    """
    if _is_conversational_only(command):
        return "conversational"
    cmd_lower = (command or "").lower()

    # Strip negated/hypothetical action clauses before scoring action verbs.
    action_text = _HYPOTHETICAL_RE.sub(" ", cmd_lower)
    action_text = _NEGATED_ACTION_RE.sub(" ", action_text)

    def _score(signals: dict[str, int], text: str) -> int:
        total = 0
        for phrase, weight in signals.items():
            if re.search(r"\b" + re.escape(phrase) + r"\b", text):
                total += weight
        return total

    action_score = _score(_ACTION_SIGNALS, action_text)
    info_score = _score(_INFO_SIGNALS, cmd_lower)
    prev_score = _score(_PREV_TASK_SIGNALS, cmd_lower)

    if _HYPOTHETICAL_RE.search(cmd_lower):
        info_score += 3

    scores = {"action": action_score, "information": info_score, "previous_task": prev_score}
    winner = max(scores, key=lambda k: scores[k])
    if scores[winner] == 0 or (winner != "action" and scores[winner] - action_score < 2):
        return "action"
    return winner


async def _handle_submit_command(
    msg: dict,
    ws: WebSocket,
    manager: ConnectionManager | UserScopedConnectionManager,
    repo: TaskRepository,
    agent_store: AgentStateStore,
    session_store: SessionReceiptStore | None = None,
    ws_user: AuthUser | None = None,
) -> None:
    """
    Handles a SUBMIT_COMMAND message with rate limiting, memory commands,
    conversation/task persistence, and user isolation.
    """
    command = (msg.get("command") or "").strip()
    if not command:
        await ws.send_text(json.dumps({
            "type": "ERROR",
            "message": "SUBMIT_COMMAND requires a non-empty 'command' field.",
        }))
        return

    user = ws_user or AuthUser(
        user_id=_OFFLINE_DEFAULT_USER_ID,
        email="offline@local.test",
        access_token="",
        exp=int(time.time()) + 86400,
    )

    limiter = get_user_rate_limiter()
    allowed, retry_after = limiter.check_rate_limit(user.user_id)
    if not allowed:
        await ws.send_text(json.dumps({
            "type": "ERROR",
            "code": "RATE_LIMITED",
            "message": f"Too many requests. Please wait {retry_after}s and try again.",
        }))
        return

    # If the active task (owned by this user) is waiting for clarification or approval, route to it.
    tab_id = msg.get("tabId")
    active_orch = get_active_orchestrator(tab_id=tab_id)
    if active_orch is not None and active_orch.state.user_id in (None, user.user_id):
        if active_orch.state.status == "waiting_for_input":
            active_orch.add_user_message(command)
            logger.info("[%s] Routed reply to waiting_for_input task.", active_orch.state.task_id)
            return
        if active_orch.state.status == "waiting_for_approval":
            lowered = command.lower().strip(" .!")
            if lowered in {"yes", "y", "confirm", "approve", "ok", "okay", "proceed", "go ahead", "submit", "do it"}:
                active_orch.resolve_approval(True)
                logger.info("[%s] Routed voice/text approval=True.", active_orch.state.task_id)
                return
            if lowered in {"no", "n", "reject", "cancel", "stop", "don't", "do not"}:
                active_orch.resolve_approval(False)
                logger.info("[%s] Routed voice/text approval=False.", active_orch.state.task_id)
                return
            active_orch.add_user_message(command)
            return

    # Enforce single active execution per browser session/tab.
    stopped = await cancel_active_orchestrators(tab_id=tab_id)
    if stopped:
        logger.info("Superseded %d prior active orchestrator(s) on new SUBMIT_COMMAND.", stopped)

    persistence = get_persistence_store()
    conversation_id = msg.get("conversation_id")
    if conversation_id:
        existing_conv = await persistence.get_conversation(user, str(conversation_id))
        if not existing_conv:
            conversation_id = None
    if not conversation_id:
        conv = await persistence.create_conversation(user, title=command[:60])
        conversation_id = conv["id"]

    await persistence.append_message(
        user,
        conversation_id,
        role="user",
        content=command,
        message_type="text",
    )

    # Zero-LLM-call explicit memory & cross-session recall handler.
    mem_result = await handle_explicit_memory_command(command, user, persistence)
    if mem_result is None:
        mem_result = await check_missing_personal_preference_for_browser_task(command, user, persistence)
    if mem_result is not None and mem_result.handled:
        task = repo.create(CreateTaskRequest(
            command=command, tab_id=tab_id, tab_url=msg.get("url"), tab_title=msg.get("title"),
        ))
        state = AgentTaskState(
            task_id=task.task_id,
            user_id=user.user_id,
            conversation_id=conversation_id,
            goal=command,
            tab_id=tab_id,
            tab_url=msg.get("url"),
            tab_title=msg.get("title"),
        )
        state.status = "completed"
        state.add_conversation("user", command)
        state.add_conversation("agent", mem_result.answer)
        agent_store.create(state)
        await persistence.upsert_task(
            user,
            task_id=task.task_id,
            conversation_id=conversation_id,
            goal=command,
            status="completed",
            verified_outcome="success",
            answer=mem_result.answer,
            answer_type=mem_result.answer_type,
            final_url=msg.get("url"),
            completed=True,
        )
        await persistence.append_message(
            user,
            conversation_id,
            role="assistant",
            content=mem_result.answer,
            message_type="answer",
            answer_type=mem_result.answer_type,
            task_id=task.task_id,
        )
        await manager.broadcast(state.record_event({
            "type": "TASK_CREATED", "task_id": task.task_id, "version": 1,
            "status": "running", "message": command[:120],
            "payload": {"conversation_id": conversation_id},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }))
        await manager.broadcast(state.record_event({
            "type": "TASK_COMPLETED", "task_id": task.task_id, "version": 1,
            "status": "completed", "message": mem_result.answer,
            "payload": {
                "outcome": "success",
                "answer": mem_result.answer,
                "answer_type": mem_result.answer_type,
                "conversation_id": conversation_id,
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }))
        return

    # Fast conversational path: greetings / capability questions need ZERO browser observation.
    if _is_conversational_only(command):
        task = repo.create(CreateTaskRequest(
            command=command, tab_id=tab_id, tab_url=msg.get("url"), tab_title=msg.get("title"),
        ))
        state = AgentTaskState(
            task_id=task.task_id, user_id=user.user_id, conversation_id=conversation_id,
            goal=command, tab_id=tab_id, tab_url=msg.get("url"), tab_title=msg.get("title"),
        )
        state.add_conversation("user", command)
        agent_store.create(state)
        await manager.broadcast(state.record_event({
            "type": "TASK_CREATED", "task_id": task.task_id, "version": 1,
            "status": "running", "message": command[:120],
            "payload": {"conversation_id": conversation_id},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }))
        provider = get_provider()
        reply, usage = await provider.generate_chat_reply(command)
        state.record_model_usage(
            usage.get("provider", ""), usage.get("model", ""), usage,
        )
        state.status = "completed"
        state.add_conversation("agent", reply)
        await persistence.upsert_task(
            user,
            task_id=task.task_id,
            conversation_id=conversation_id,
            goal=command,
            status="completed",
            verified_outcome="success",
            answer=reply,
            answer_type="direct_answer",
            final_url=msg.get("url"),
            completed=True,
        )
        await persistence.append_message(
            user,
            conversation_id,
            role="assistant",
            content=reply,
            message_type="answer",
            answer_type="direct_answer",
            task_id=task.task_id,
        )
        await manager.broadcast(state.record_event({
            "type": "TASK_COMPLETED", "task_id": task.task_id, "version": 1,
            "status": "completed", "message": reply,
            "payload": {"conversational": True, "conversation_id": conversation_id},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }))
        return

    # Create legacy task record (for /tasks REST endpoints).
    request = CreateTaskRequest(
        command=command,
        tab_id=msg.get("tabId"),
        tab_url=msg.get("url"),
        tab_title=msg.get("title"),
    )
    task = repo.create(request)

    logger.info(
        "Task created via WS: %s | command=%r | tab=%s",
        task.task_id, task.command[:60], task.tab_url or "none",
    )

    # Create Phase 3/4 agent state with user & conversation ownership.
    state = AgentTaskState(
        task_id=task.task_id,
        user_id=user.user_id,
        conversation_id=conversation_id,
        goal=command,
        tab_id=msg.get("tabId"),
        tab_url=msg.get("url"),
        tab_title=msg.get("title"),
    )
    state.add_conversation("user", command)
    agent_store.create(state)
    await persistence.upsert_task(
        user,
        task_id=task.task_id,
        conversation_id=conversation_id,
        goal=command,
        status="running",
        final_url=task.tab_url,
    )

    # Broadcast TASK_CREATED immediately so the UI responds.
    await manager.broadcast({
        "type": "TASK_CREATED",
        "task_id": task.task_id,
        "version": state.version,
        "status": "created",
        "message": f"Task received. Starting agent…\nGoal: {command[:120]}",
        "payload": {
            "tab_url": task.tab_url,
            "tab_title": task.tab_title,
            "conversation_id": conversation_id,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    # Advisory intent routing hint, verified cross-task receipts, and bounded semantic memory.
    intent_hint = score_intent(command)
    if session_store is not None:
        receipt_summary = session_store.get_context_summary(goal=command, current_url=task.tab_url)
        if receipt_summary:
            state.working_memory.discovered_facts.append(
                f"Session receipts (verified outcomes, data only): {receipt_summary}"
            )
    memory_ctx = await build_relevant_memory_context(command, user, persistence)
    if memory_ctx:
        state.working_memory.discovered_facts.append(memory_ctx)
    if intent_hint == "information":
        state.working_memory.pending_steps.append(
            "Advisory: information request — answer directly from grounded page content/headings or call read_page."
        )
    elif intent_hint == "previous_task":
        state.working_memory.pending_steps.append(
            "Advisory: previous-task question — answer from verified session receipts above."
        )

    async def _persist_assistant_msg(
        msg_state: AgentTaskState,
        content: str,
        message_type: str = "answer",
        answer_type: str | None = None,
    ) -> None:
        if not content:
            return
        try:
            await persistence.append_message(
                user,
                conversation_id,
                role="assistant",
                content=content,
                message_type=message_type,
                answer_type=answer_type,
                task_id=msg_state.task_id,
            )
        except Exception as exc:
            logger.warning("[%s] Assistant message persistence failed: %s", msg_state.task_id, type(exc).__name__)

    async def _persist_finished_task(
        finished_state: AgentTaskState,
        receipt: Any,
        outcome: str,
        answer: str | None,
        answer_type: str | None,
        failure_reason: str | None,
    ) -> None:
        verified_map = {"success": "success", "partial": "partial", "failure": "failed", "failed": "failed", "cancelled": "cancelled"}
        v_outcome = verified_map.get(outcome, "unknown")
        try:
            await persistence.upsert_task(
                user,
                task_id=finished_state.task_id,
                conversation_id=conversation_id,
                goal=finished_state.goal,
                status=finished_state.status,
                verified_outcome=v_outcome,
                answer=answer,
                answer_type=answer_type,
                failure_reason=failure_reason,
                final_url=getattr(receipt, "final_url", None) or finished_state.tab_url,
                completed=True,
            )
        except Exception as exc:
            logger.warning("[%s] Task upsert persistence failed: %s", finished_state.task_id, type(exc).__name__)

        if receipt and getattr(receipt, "actions", None):
            for idx, act in enumerate(receipt.actions):
                try:
                    await persistence.save_action_receipt(
                        user,
                        task_id=finished_state.task_id,
                        step_index=idx,
                        action_type=act.action_type,
                        target_description=act.target,
                        execution_status="executed" if act.status == "executed" else "failed",
                        verification_status="verified" if act.verified else "unverified",
                        verification_evidence=act.evidence,
                        is_backend_verified=True,
                    )
                except Exception as exc:
                    logger.warning("[%s] Receipt %d persistence failed: %s", finished_state.task_id, idx, type(exc).__name__)

        if answer:
            await _persist_assistant_msg(
                finished_state,
                answer,
                message_type="error" if outcome in ("failure", "failed") else "answer",
                answer_type=answer_type,
            )

    # Start orchestrator with per-task tool-calling provider.
    provider = create_task_provider(goal=command)
    orch = Orchestrator(
        state=state,
        manager=manager,
        provider=provider,
        session_store=session_store,
        on_task_finished=_persist_finished_task,
        on_assistant_message=_persist_assistant_msg,
    )
    orch.start()
    logger.info("[%s] Orchestrator started.", task.task_id)


# ---------------------------------------------------------------------------
# OBSERVATION_RESPONSE — deliver to orchestrator
# ---------------------------------------------------------------------------

async def _handle_observation_response(
    msg: dict,
    manager: ConnectionManager | UserScopedConnectionManager,
    agent_store: AgentStateStore,
    ws_user: AuthUser | None = None,
) -> None:
    """
    Route an observation from the extension to the waiting orchestrator.

    Also updates the diagnostic store (Phase 2 compatibility).
    """
    task_id = msg.get("task_id")
    task_version = msg.get("task_version")

    # Validate task ownership & version (stale-action and cross-user defence).
    if task_id:
        state = agent_store.get(task_id)
        if state and ws_user is not None and state.user_id not in (None, ws_user.user_id):
            logger.warning("[%s] Cross-user OBSERVATION_RESPONSE rejected.", task_id)
            return
        if state and task_version is not None and state.version != task_version:
            logger.warning(
                "[%s] Stale OBSERVATION_RESPONSE (expected v%d, got v%d). Discarding.",
                task_id, state.version, task_version,
            )
            return

    orch = get_orchestrator(task_id) if task_id else None
    if orch:
        orch.on_observation_received(msg)
    else:
        # Phase 2 diagnostic path: store in diagnostic store and broadcast.
        try:
            obs = ObservationResponse(
                observation_id=msg.get("observationId", 0),
                tab_id=msg.get("tabId"),
                url=msg.get("url"),
                title=msg.get("title"),
                compact=msg.get("compact", ""),
                structured=msg.get("structured", {}),
            )
            from app.api.actions import store_observation
            store_observation(obs)
        except Exception as exc:
            logger.warning("Failed to parse observation response: %s", exc)
        await manager.broadcast(msg)


# ---------------------------------------------------------------------------
# ACTION_RESPONSE — deliver to orchestrator
# ---------------------------------------------------------------------------

async def _handle_action_response(
    msg: dict,
    manager: ConnectionManager | UserScopedConnectionManager,
    agent_store: AgentStateStore,
    ws_user: AuthUser | None = None,
) -> None:
    """
    Route an action result from the extension to the waiting orchestrator.

    Also updates the diagnostic store (Phase 2 compatibility).
    """
    task_id = msg.get("task_id")
    task_version = msg.get("task_version")

    # Ownership & stale-action rejection.
    if task_id:
        state = agent_store.get(task_id)
        if state and ws_user is not None and state.user_id not in (None, ws_user.user_id):
            logger.warning("[%s] Cross-user ACTION_RESPONSE rejected.", task_id)
            return
        if state and task_version is not None and state.version != task_version:
            logger.warning(
                "[%s] Stale ACTION_RESPONSE (expected v%d, got v%d). Discarding.",
                task_id, state.version, task_version,
            )
            return

    orch = get_orchestrator(task_id) if task_id else None
    if orch:
        orch.on_action_result_received(msg.get("result", {}))
    else:
        # Phase 2 diagnostic path.
        try:
            result_data = msg.get("result", {})
            result = ActionResult(
                status=ActionStatus(result_data.get("status", "failed")),
                action=ActionType(result_data.get("action", "observe")),
                ref=result_data.get("ref"),
                result=result_data.get("result", {}),
                error=result_data.get("error"),
                observation_id=result_data.get("observationId"),
            )
            from app.api.actions import store_action_result
            store_action_result(result)
        except Exception as exc:
            logger.warning("Failed to parse action response: %s", exc)
        await manager.broadcast(msg)
