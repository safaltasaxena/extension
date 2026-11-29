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

import json
import logging
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.agent.agent_state_store import AgentStateStore, get_agent_state_store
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
from app.services.connection_manager import ConnectionManager, get_connection_manager
from app.services.task_repository import TaskRepository, get_task_repository

logger = logging.getLogger("vba.ws")
router = APIRouter()


@router.websocket("/ws")
async def websocket_endpoint(
    ws: WebSocket,
    manager: ConnectionManager = Depends(get_connection_manager),
    repo: TaskRepository = Depends(get_task_repository),
    agent_store: AgentStateStore = Depends(get_agent_state_store),
) -> None:
    """
    Main WebSocket endpoint for the Voice Browser Agent extension.

    Accepts connections from both the Chrome extension service worker and
    the diagnostic side panel. All real-time communication goes through here.
    """
    await manager.connect(ws)
    session_store = SessionReceiptStore()

    try:
        while True:
            raw = await ws.receive_text()

            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_text(json.dumps({"type": "ERROR", "message": "Invalid JSON."}))
                continue

            msg_type = msg.get("type")

            if msg_type == "PING":
                await ws.send_text(json.dumps({"type": "PONG"}))

            elif msg_type == "SUBMIT_COMMAND":
                await _handle_submit_command(msg, ws, manager, repo, agent_store, session_store)

            elif msg_type == "OBSERVATION_RESPONSE":
                await _handle_observation_response(msg, manager, agent_store)

            elif msg_type == "ACTION_RESPONSE":
                await _handle_action_response(msg, manager, agent_store)

            elif msg_type in ("REQUEST_OBSERVATION", "REQUEST_ACTION"):
                # Diagnostic relay (Phase 2 diag panel).
                await manager.broadcast(msg)

            else:
                await ws.send_text(json.dumps({
                    "type": "ERROR",
                    "message": f"Unknown message type: {msg_type!r}",
                }))

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected normally.")
    except Exception as exc:
        logger.exception("Unexpected WebSocket error: %s", exc)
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
    manager: ConnectionManager,
    repo: TaskRepository,
    agent_store: AgentStateStore,
    session_store: SessionReceiptStore | None = None,
) -> None:
    """
    Handles a SUBMIT_COMMAND message.

    Phase 3: creates an AgentTaskState and starts the Orchestrator loop.
    The legacy TaskRepository is still populated for backwards compatibility
    with the existing /tasks REST endpoints.
    """
    command = (msg.get("command") or "").strip()
    if not command:
        await ws.send_text(json.dumps({
            "type": "ERROR",
            "message": "SUBMIT_COMMAND requires a non-empty 'command' field.",
        }))
        return

    # If the active task is waiting for clarification or approval, route this
    # voice/text message to the existing task instead of cancelling it!
    tab_id = msg.get("tabId")
    active_orch = get_active_orchestrator(tab_id=tab_id)
    if active_orch is not None:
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

    # Fast conversational path: greetings / capability questions need ZERO browser observation.
    if _is_conversational_only(command):
        task = repo.create(CreateTaskRequest(
            command=command, tab_id=tab_id, tab_url=msg.get("url"), tab_title=msg.get("title"),
        ))
        state = AgentTaskState(
            task_id=task.task_id, goal=command, tab_id=tab_id,
            tab_url=msg.get("url"), tab_title=msg.get("title"),
        )
        state.add_conversation("user", command)
        agent_store.create(state)
        await manager.broadcast(state.record_event({
            "type": "TASK_CREATED", "task_id": task.task_id, "version": 1,
            "status": "running", "message": command[:120],
            "payload": {}, "timestamp": datetime.now(timezone.utc).isoformat(),
        }))
        provider = get_provider()
        reply, usage = await provider.generate_chat_reply(command)
        state.record_model_usage(
            usage.get("provider", ""), usage.get("model", ""), usage,
        )
        state.status = "completed"
        state.add_conversation("agent", reply)
        await manager.broadcast(state.record_event({
            "type": "TASK_COMPLETED", "task_id": task.task_id, "version": 1,
            "status": "completed", "message": reply,
            "payload": {"conversational": True}, "timestamp": datetime.now(timezone.utc).isoformat(),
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

    # Create Phase 3 agent state.
    state = AgentTaskState(
        task_id=task.task_id,
        goal=command,
        tab_id=msg.get("tabId"),
        tab_url=msg.get("url"),
        tab_title=msg.get("title"),
    )
    state.add_conversation("user", command)
    agent_store.create(state)

    # Broadcast TASK_CREATED immediately so the UI responds.
    await manager.broadcast({
        "type": "TASK_CREATED",
        "task_id": task.task_id,
        "version": state.version,
        "status": "created",
        "message": f"Task received. Starting agent…\nGoal: {command[:120]}",
        "payload": {"tab_url": task.tab_url, "tab_title": task.tab_title},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    # Advisory intent routing hint & verified cross-task receipts.
    intent_hint = score_intent(command)
    if session_store is not None:
        receipt_summary = session_store.get_context_summary(goal=command, current_url=task.tab_url)
        if receipt_summary:
            state.working_memory.discovered_facts.append(
                f"Session receipts (verified outcomes, data only): {receipt_summary}"
            )
    if intent_hint == "information":
        state.working_memory.pending_steps.append(
            "Advisory: information request — answer directly from grounded page content/headings or call read_page."
        )
    elif intent_hint == "previous_task":
        state.working_memory.pending_steps.append(
            "Advisory: previous-task question — answer from verified session receipts above."
        )

    # Start orchestrator with per-task tool-calling provider.
    provider = create_task_provider(goal=command)
    orch = Orchestrator(state=state, manager=manager, provider=provider, session_store=session_store)
    orch.start()
    logger.info("[%s] Orchestrator started.", task.task_id)


# ---------------------------------------------------------------------------
# OBSERVATION_RESPONSE — deliver to orchestrator
# ---------------------------------------------------------------------------

async def _handle_observation_response(
    msg: dict,
    manager: ConnectionManager,
    agent_store: AgentStateStore,
) -> None:
    """
    Route an observation from the extension to the waiting orchestrator.

    Also updates the diagnostic store (Phase 2 compatibility).
    """
    task_id = msg.get("task_id")
    task_version = msg.get("task_version")

    # Validate task version if provided (stale-action defence).
    if task_id and task_version is not None:
        state = agent_store.get(task_id)
        if state and state.version != task_version:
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
    manager: ConnectionManager,
    agent_store: AgentStateStore,
) -> None:
    """
    Route an action result from the extension to the waiting orchestrator.

    Also updates the diagnostic store (Phase 2 compatibility).
    """
    task_id = msg.get("task_id")
    task_version = msg.get("task_version")

    # Stale-action rejection.
    if task_id and task_version is not None:
        state = agent_store.get(task_id)
        if state and state.version != task_version:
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
