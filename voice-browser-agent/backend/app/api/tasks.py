"""
REST API routes for task lifecycle management.

Endpoints:
  GET  /health        — Backend health check.
  POST /tasks         — Create a new task.
  GET  /tasks/{id}    — Retrieve a task by ID.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.agent.models import CreateTaskRequest, TaskResponse, TaskStatus
from app.auth.supabase_auth import AuthUser, get_current_user, is_auth_required
from app.services.task_repository import TaskRepository, get_task_repository

logger = logging.getLogger("vba.api")
router = APIRouter()
_TASK_OWNERS: dict[str, str] = {}


@router.get("/health", summary="Backend health check")
async def health() -> dict[str, str]:
    """Returns a simple status object to confirm the backend is running."""
    return {"status": "ok"}


@router.get("/ready", summary="Backend readiness check")
async def ready() -> dict[str, str | bool]:
    """Confirms configuration and provider readiness without leaking secrets."""
    import os
    provider = os.environ.get("LLM_PROVIDER", "groq").strip().lower()
    supabase_configured = bool(os.environ.get("SUPABASE_URL", "").strip() and os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip())
    return {
        "status": "ready",
        "provider": provider,
        "auth_required": is_auth_required(),
        "supabase_configured": supabase_configured,
    }


@router.post(
    "/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new agent task",
)
async def create_task(
    request: CreateTaskRequest,
    repo: TaskRepository = Depends(get_task_repository),
    user: AuthUser = Depends(get_current_user),
) -> TaskResponse:
    """
    Creates a task from the user's command and returns it.

    The task starts in the CREATED state. Execution is not implemented
    in Phase 1 — the status will show 'created' until subsequent phases
    add the agent execution loop.

    Returns 422 if the request body fails Pydantic validation.
    """
    if not request.command.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Command must not be blank.",
        )

    task = repo.create(request)
    _TASK_OWNERS[task.task_id] = user.user_id
    logger.info("Task created: %s | command=%r", task.task_id, task.command[:60])

    return TaskResponse(
        task_id=task.task_id,
        version=task.version,
        status=task.status,
        command=task.command,
        tab_url=task.tab_url,
        created_at=task.created_at,
    )


@router.get(
    "/tasks/{task_id}",
    response_model=TaskResponse,
    summary="Retrieve a task by ID",
)
async def get_task(
    task_id: str,
    repo: TaskRepository = Depends(get_task_repository),
    user: AuthUser = Depends(get_current_user),
) -> TaskResponse:
    """
    Returns the current state of the task with the given ID.

    Returns 404 if the task ID does not exist.
    """
    task = repo.get(task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id!r} not found.",
        )
    owner = _TASK_OWNERS.get(task_id)
    if (is_auth_required() or owner is not None) and owner != user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this task.",
        )

    return TaskResponse(
        task_id=task.task_id,
        version=task.version,
        status=task.status,
        command=task.command,
        tab_url=task.tab_url,
        created_at=task.created_at,
    )
