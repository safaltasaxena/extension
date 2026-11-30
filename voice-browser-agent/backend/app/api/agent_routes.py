"""
Phase 3 agent control REST endpoints.

Endpoints:
  POST /tasks/{id}/message  — Send a user message / correction to a running task.
  POST /tasks/{id}/pause    — Pause a running task.
  POST /tasks/{id}/resume   — Resume a paused task.
  POST /tasks/{id}/cancel   — Cancel a task.
  POST /tasks/{id}/approval — Approve or reject a pending consequential action.
  GET  /tasks/{id}/state    — Get full runtime task state summary.
  GET  /tasks               — List all tasks (summary only).

All endpoints require the task to exist in the agent state store.
Approval is validated against the current task version — stale approvals
are rejected (doc 03 §11, doc 04 §2).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.agent.agent_state_store import get_agent_state_store
from app.agent.orchestrator import get_orchestrator
from app.agent.task_state import InterruptionReason
from app.auth.supabase_auth import AuthUser, get_current_user, is_auth_required

logger = logging.getLogger("vba.agent_routes")
router = APIRouter(prefix="/tasks", tags=["agent"])


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class MessageRequest(BaseModel):
    """User message, correction or clarification reply."""
    text: str = Field(..., min_length=1, max_length=4096)


class ApprovalRequest(BaseModel):
    """Approval or rejection for a pending consequential action."""
    approved: bool = Field(..., description="True to approve, False to reject.")
    task_version: int = Field(
        ...,
        description="The task version the approval applies to. Must match current version.",
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_task_or_404(task_id: str, user: AuthUser | None = None):
    store = get_agent_state_store()
    state = store.get(task_id)
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id!r} not found.",
        )
    if user is not None and (is_auth_required() or state.user_id is not None):
        if state.user_id != user.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to this task.",
            )
    return state


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("", summary="List all tasks")
async def list_tasks(user: AuthUser = Depends(get_current_user)) -> list[dict]:
    """Return summary of all tasks owned by the authenticated user."""
    store = get_agent_state_store()
    if is_auth_required():
        return [s.to_summary() for s in store.list_all() if s.user_id == user.user_id]
    return [s.to_summary() for s in store.list_all() if s.user_id in (None, user.user_id)]


@router.get("/active", summary="Get active task state and missed events")
async def get_active_task(
    tab_id: int | None = None,
    since_seq: int = 0,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    """
    Restore authoritative state and missed events after navigation,
    side-panel reopening, or WebSocket reconnection.
    """
    store = get_agent_state_store()
    if is_auth_required():
        candidates = [s for s in store.list_all() if not s.superseded and s.user_id == user.user_id]
    else:
        candidates = [s for s in store.list_all() if not s.superseded and s.user_id in (None, user.user_id)]
    if tab_id is not None:
        tab_matches = [s for s in candidates if s.tab_id == tab_id]
        if tab_matches:
            candidates = tab_matches

    if not candidates:
        return {"task": None, "events": []}

    # Prefer a currently active task; otherwise return the most recently updated task.
    active = [
        s for s in candidates
        if s.status not in ("completed", "failed", "cancelled")
    ]
    chosen = max(active or candidates, key=lambda s: s.updated_at)
    missed = [e for e in chosen.event_history if e.get("seq", 0) > since_seq]
    return {"task": chosen.to_summary(), "events": missed}


@router.get("/{task_id}/state", summary="Get task runtime state")
async def get_task_state(task_id: str, user: AuthUser = Depends(get_current_user)) -> dict:
    """Return the full runtime state summary for a task."""
    state = _get_task_or_404(task_id, user)
    return state.to_summary()


@router.post("/{task_id}/message", summary="Send message / correction to agent")
async def send_message(
    task_id: str,
    body: MessageRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    """
    Send a user message, correction or clarification to a running task.

    If the task is waiting_for_input, the message resumes it.
    If running, it is treated as a correction (increments task version).
    """
    state = _get_task_or_404(task_id, user)
    orch = get_orchestrator(task_id)

    if state.superseded:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Task was superseded by a newer command.",
        )

    if state.status in ("completed", "failed", "cancelled"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task is {state.status} and cannot receive messages.",
        )

    if orch is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No active orchestrator for this task.",
        )

    orch.add_user_message(body.text)
    logger.info("[%s] User message: %r", task_id, body.text[:80])
    return {"ok": True, "task_version": state.version}


@router.post("/{task_id}/pause", summary="Pause task")
async def pause_task(task_id: str, user: AuthUser = Depends(get_current_user)) -> dict:
    """Pause a running task. The task can be resumed later."""
    state = _get_task_or_404(task_id, user)
    orch = get_orchestrator(task_id)

    if state.status not in ("running", "waiting_for_input"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot pause a task with status {state.status!r}.",
        )

    if orch:
        orch.interrupt(InterruptionReason.USER_PAUSE, "Paused by user.")
    else:
        state.paused = True
        state.status = "paused"
        state.touch()

    return {"ok": True, "status": state.status}


@router.post("/{task_id}/resume", summary="Resume paused task")
async def resume_task(task_id: str, user: AuthUser = Depends(get_current_user)) -> dict:
    """Resume a paused task."""
    state = _get_task_or_404(task_id, user)
    orch = get_orchestrator(task_id)

    if state.status != "paused":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task status is {state.status!r}, not 'paused'.",
        )

    if orch:
        orch.resume()
    else:
        state.paused = False
        state.status = "running"
        state.touch()

    return {"ok": True, "status": state.status}


@router.post("/{task_id}/cancel", summary="Cancel task")
async def cancel_task(task_id: str, user: AuthUser = Depends(get_current_user)) -> dict:
    """Cancel a task immediately. Cannot be undone."""
    state = _get_task_or_404(task_id, user)
    orch = get_orchestrator(task_id)

    if state.superseded:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Task was superseded by a newer command.",
        )

    if state.status in ("completed", "failed", "cancelled"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task is already {state.status!r}.",
        )

    if orch:
        orch.stop()
    else:
        state.cancelled = True
        state.status = "cancelled"
        state.touch()

    logger.info("[%s] Task cancelled.", task_id)
    return {"ok": True, "status": "cancelled"}


@router.post("/{task_id}/approval", summary="Approve or reject pending action")
async def resolve_approval(
    task_id: str,
    body: ApprovalRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    """
    Approve or reject the pending consequential action.

    The task_version in the request must match the current task version.
    If it does not, the approval is rejected (stale payload guard).
    """
    state = _get_task_or_404(task_id, user)
    orch = get_orchestrator(task_id)

    if state.pending_approval is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No pending approval for this task.",
        )

    # Version guard: reject stale approvals.
    if body.task_version != state.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Approval version {body.task_version} does not match "
                f"current task version {state.version}. "
                "The task has changed — please review the new approval request."
            ),
        )

    if orch is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No active orchestrator to receive approval.",
        )

    ok = orch.resolve_approval(body.approved)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval resolution failed (stale version or no pending approval).",
        )

    logger.info("[%s] Approval: %s (version=%d)", task_id, body.approved, body.task_version)
    return {"ok": True, "approved": body.approved, "task_version": state.version}
