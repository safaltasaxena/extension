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
from app.services.task_repository import TaskRepository, get_task_repository

logger = logging.getLogger("vba.api")
router = APIRouter()


@router.get("/health", summary="Backend health check")
async def health() -> dict[str, str]:
    """Returns a simple status object to confirm the backend is running."""
    return {"status": "ok"}


@router.post(
    "/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new agent task",
)
async def create_task(
    request: CreateTaskRequest,
    repo: TaskRepository = Depends(get_task_repository),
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

    return TaskResponse(
        task_id=task.task_id,
        version=task.version,
        status=task.status,
        command=task.command,
        tab_url=task.tab_url,
        created_at=task.created_at,
    )
