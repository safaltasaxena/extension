"""
Agent state store — in-memory registry of AgentTaskState instances.

One store is shared across the application (FastAPI singleton pattern).
Provides create, get, list and delete operations.

This will migrate to PostgreSQL in a later phase. The interface is
intentionally simple to make that migration straightforward.
"""
from __future__ import annotations

from app.agent.task_state import AgentTaskState


class AgentStateStore:
    """Thread-safe (asyncio single-threaded) in-memory store for AgentTaskState."""

    def __init__(self) -> None:
        self._states: dict[str, AgentTaskState] = {}

    def create(self, state: AgentTaskState) -> AgentTaskState:
        """Store a new AgentTaskState and return it."""
        self._states[state.task_id] = state
        return state

    def get(self, task_id: str) -> AgentTaskState | None:
        """Return the state for the given task ID, or None."""
        return self._states.get(task_id)

    def list_all(self) -> list[AgentTaskState]:
        """Return all states in insertion order."""
        return list(self._states.values())

    def delete(self, task_id: str) -> None:
        """Remove a state from the store."""
        self._states.pop(task_id, None)

    def count(self) -> int:
        return len(self._states)


# Module-level singleton.
_store = AgentStateStore()


def get_agent_state_store() -> AgentStateStore:
    """FastAPI dependency that returns the shared agent state store."""
    return _store
