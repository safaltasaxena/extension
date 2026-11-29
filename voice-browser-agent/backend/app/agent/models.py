"""
Pydantic schemas for tasks and messages in the Voice Browser Agent.

Responsibilities:
- Define the TaskStatus enumeration used across the API.
- Define request and response models for task creation and retrieval.
- Define the structure of task events emitted over WebSocket.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    """Lifecycle states for a browser-agent task."""
    CREATED = "created"
    RUNNING = "running"
    WAITING_FOR_INPUT = "waiting_for_input"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class CreateTaskRequest(BaseModel):
    """Payload sent by the client to create a new task."""

    command: str = Field(
        ...,
        min_length=1,
        max_length=4096,
        description="The natural-language goal or command from the user.",
    )
    tab_id: int | None = Field(
        default=None,
        description="Chrome tab ID targeted by this task. Null if unknown.",
    )
    tab_url: str | None = Field(
        default=None,
        max_length=2048,
        description="URL of the targeted tab at the time of submission.",
    )
    tab_title: str | None = Field(
        default=None,
        max_length=512,
        description="Page title of the targeted tab.",
    )


class Task(BaseModel):
    """Full task record stored in the in-memory repository."""

    task_id: str = Field(description="Unique task identifier (UUID).")
    version: int = Field(description="Increments on each state-changing update.")
    status: TaskStatus = Field(description="Current lifecycle state.")
    command: str = Field(description="Original user command.")
    tab_id: int | None = Field(description="Target Chrome tab ID.")
    tab_url: str | None = Field(description="URL at task creation time.")
    tab_title: str | None = Field(description="Page title at task creation time.")
    created_at: datetime = Field(description="UTC timestamp of creation.")
    updated_at: datetime = Field(description="UTC timestamp of last update.")


class TaskResponse(BaseModel):
    """API response for task creation and retrieval."""

    task_id: str
    version: int
    status: TaskStatus
    command: str
    tab_url: str | None
    created_at: datetime


class TaskEvent(BaseModel):
    """
    WebSocket event emitted to the side panel when a task changes state.

    Every event carries the task ID and version so the side panel can
    detect and discard stale events from a previous task version.
    """

    type: str = Field(description="Event type string, e.g. 'TASK_CREATED'.")
    task_id: str
    version: int
    status: TaskStatus
    message: str = Field(description="Human-readable description of this event.")
    payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional structured data for this event.",
    )
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
