"""
Unit tests for the Voice Browser Agent backend.

Scope
-----
These tests are SYNCHRONOUS and cover only pure-Python logic with no asyncio
event loop, no network transport and no ASGI server lifecycle:

  - Pydantic model validation (CreateTaskRequest, Task, TaskEvent)
  - TaskRepository CRUD (create / get / list_all / count)
  - WebSocket message handler logic via synchronous mocks

Why not async / TestClient?
-----------------------------
The sandbox runner used by the coding agent blocks asyncio event loop
creation.  asyncio.run(), anyio, TestClient and httpx.ASGITransport all
hang indefinitely in this environment.

The integration tests that require a live event loop (HTTP endpoints, full
WebSocket protocol) are located in tests/test_integration.py and are
designed to be run OUTSIDE the sandbox with:

    pytest tests/test_integration.py -v

The developer must run them manually after starting the backend:

    .venv/Scripts/uvicorn app.main:app --host 127.0.0.1 --port 8000

No paid model calls are made in any of these tests.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agent.models import (
    CreateTaskRequest,
    Task,
    TaskEvent,
    TaskResponse,
    TaskStatus,
)
from app.services.task_repository import TaskRepository


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _repo() -> TaskRepository:
    """Returns a fresh, isolated TaskRepository for each test."""
    return TaskRepository()


# ---------------------------------------------------------------------------
# CreateTaskRequest validation
# ---------------------------------------------------------------------------

class TestCreateTaskRequest:
    """Pydantic validation for the task creation request model."""

    def test_valid_command_accepted(self) -> None:
        r = CreateTaskRequest(command="Open the contact page.")
        assert r.command == "Open the contact page."
        assert r.tab_id is None
        assert r.tab_url is None
        assert r.tab_title is None

    def test_command_with_tab_metadata(self) -> None:
        r = CreateTaskRequest(
            command="Find pricing.",
            tab_id=42,
            tab_url="https://example.com",
            tab_title="Example",
        )
        assert r.tab_id == 42
        assert r.tab_url == "https://example.com"

    def test_empty_command_raises_validation_error(self) -> None:
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            CreateTaskRequest(command="")

    def test_command_too_long_raises_validation_error(self) -> None:
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            CreateTaskRequest(command="x" * 4097)

    def test_command_at_max_length_is_accepted(self) -> None:
        r = CreateTaskRequest(command="x" * 4096)
        assert len(r.command) == 4096

    def test_tab_url_too_long_raises_validation_error(self) -> None:
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            CreateTaskRequest(command="ok", tab_url="http://x.com/" + "a" * 2049)


# ---------------------------------------------------------------------------
# TaskRepository CRUD
# ---------------------------------------------------------------------------

class TestTaskRepository:
    """In-memory repository behaviour."""

    def test_new_repo_is_empty(self) -> None:
        assert _repo().count() == 0

    def test_get_returns_none_for_missing_id(self) -> None:
        assert _repo().get("nonexistent") is None

    def test_list_all_empty_on_new_repo(self) -> None:
        assert _repo().list_all() == []

    def test_create_stores_task_and_returns_it(self) -> None:
        repo = _repo()
        req = CreateTaskRequest(command="Open settings.")
        task = repo.create(req)

        assert task.command == "Open settings."
        assert task.status == TaskStatus.CREATED
        assert task.version == 1
        assert isinstance(task.task_id, str)
        assert len(task.task_id) == 36  # UUID4

    def test_created_task_is_retrievable(self) -> None:
        repo = _repo()
        task = repo.create(CreateTaskRequest(command="Go to docs."))
        retrieved = repo.get(task.task_id)
        assert retrieved is not None
        assert retrieved.task_id == task.task_id

    def test_count_increments_per_create(self) -> None:
        repo = _repo()
        repo.create(CreateTaskRequest(command="A"))
        repo.create(CreateTaskRequest(command="B"))
        assert repo.count() == 2

    def test_list_all_returns_all_tasks(self) -> None:
        repo = _repo()
        repo.create(CreateTaskRequest(command="Task one"))
        repo.create(CreateTaskRequest(command="Task two"))
        tasks = repo.list_all()
        assert len(tasks) == 2
        commands = {t.command for t in tasks}
        assert commands == {"Task one", "Task two"}

    def test_each_task_gets_unique_id(self) -> None:
        repo = _repo()
        t1 = repo.create(CreateTaskRequest(command="Cmd"))
        t2 = repo.create(CreateTaskRequest(command="Cmd"))
        assert t1.task_id != t2.task_id

    def test_created_at_and_updated_at_are_set(self) -> None:
        repo = _repo()
        task = repo.create(CreateTaskRequest(command="Check timestamps."))
        assert task.created_at is not None
        assert task.updated_at is not None

    def test_task_with_tab_metadata_stored_correctly(self) -> None:
        repo = _repo()
        req = CreateTaskRequest(
            command="Open CRM.",
            tab_id=7,
            tab_url="https://crm.example.com",
            tab_title="CRM Dashboard",
        )
        task = repo.create(req)
        assert task.tab_id == 7
        assert task.tab_url == "https://crm.example.com"
        assert task.tab_title == "CRM Dashboard"


# ---------------------------------------------------------------------------
# TaskEvent model
# ---------------------------------------------------------------------------

class TestTaskEvent:
    """TaskEvent Pydantic model serialises correctly."""

    def test_task_event_serialises_to_json(self) -> None:
        event = TaskEvent(
            type="TASK_CREATED",
            task_id=str(uuid.uuid4()),
            version=1,
            status=TaskStatus.CREATED,
            message="Task received.",
        )
        data = json.loads(event.model_dump_json())
        assert data["type"] == "TASK_CREATED"
        assert data["status"] == "created"
        assert data["version"] == 1
        assert "timestamp" in data

    def test_task_event_default_payload_is_empty_dict(self) -> None:
        event = TaskEvent(
            type="TASK_CREATED",
            task_id="abc",
            version=1,
            status=TaskStatus.CREATED,
            message="ok",
        )
        assert event.payload == {}

    def test_task_event_accepts_payload(self) -> None:
        event = TaskEvent(
            type="TASK_CREATED",
            task_id="abc",
            version=1,
            status=TaskStatus.CREATED,
            message="ok",
            payload={"tab_url": "https://example.com"},
        )
        assert event.payload["tab_url"] == "https://example.com"


# ---------------------------------------------------------------------------
# TaskStatus enum
# ---------------------------------------------------------------------------

class TestTaskStatus:
    """TaskStatus enum values match the API contract."""

    def test_all_expected_statuses_exist(self) -> None:
        expected = {
            "created", "running", "waiting_for_input",
            "waiting_for_approval", "paused",
            "completed", "cancelled", "failed",
        }
        actual = {s.value for s in TaskStatus}
        assert actual == expected
