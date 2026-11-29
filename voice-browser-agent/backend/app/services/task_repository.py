"""
In-memory task repository for Phase 1.

Responsibilities:
- Store and retrieve Task records by task ID.
- Generate unique task IDs.
- Provide a simple interface that can be replaced with PostgreSQL in Phase 2.

No persistence across server restarts. All data is lost when the server stops.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.agent.models import CreateTaskRequest, Task, TaskStatus


class TaskRepository:
    """
    Thread-safe (asyncio single-threaded) in-memory store for Task records.

    Methods mirror what a database repository would expose, making the
    transition to PostgreSQL in Phase 2 straightforward.
    """

    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}

    def create(self, request: CreateTaskRequest) -> Task:
        """
        Creates a new Task from the given request and stores it.

        Returns the newly created Task with status CREATED and version 1.
        """
        now = datetime.now(timezone.utc)
        task = Task(
            task_id=str(uuid.uuid4()),
            version=1,
            status=TaskStatus.CREATED,
            command=request.command,
            tab_id=request.tab_id,
            tab_url=request.tab_url,
            tab_title=request.tab_title,
            created_at=now,
            updated_at=now,
        )
        self._tasks[task.task_id] = task
        return task

    def get(self, task_id: str) -> Task | None:
        """Returns the Task with the given ID, or None if not found."""
        return self._tasks.get(task_id)

    def list_all(self) -> list[Task]:
        """Returns all stored tasks in creation order."""
        return list(self._tasks.values())

    def count(self) -> int:
        """Returns the total number of stored tasks."""
        return len(self._tasks)


# Module-level singleton. Injected into routes via FastAPI dependency.
_repository = TaskRepository()


def get_task_repository() -> TaskRepository:
    """FastAPI dependency that returns the shared in-memory repository."""
    return _repository
