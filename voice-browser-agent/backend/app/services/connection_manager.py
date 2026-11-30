"""
WebSocket connection manager for real-time task event delivery.

Responsibilities:
- Maintain the set of active WebSocket connections.
- Broadcast task events to all connected side panels.
- Cleanly remove connections on disconnect.

A single connection manager instance is shared across the application.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import WebSocket
from pydantic import BaseModel

logger = logging.getLogger("vba.ws")


class ConnectionManager:
    """
    Manages active WebSocket connections from extension side panels.

    All methods are synchronous and safe to call from async context since
    FastAPI's event loop is single-threaded per worker.
    """

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._ws_users: dict[WebSocket, str] = {}

    async def connect(self, ws: WebSocket) -> None:
        """
        Accepts a new WebSocket connection and registers it.

        @param ws: The incoming WebSocket from FastAPI.
        """
        await ws.accept()
        self._connections.add(ws)
        logger.info("Client connected. Total connections: %d", len(self._connections))

    def bind_user(self, ws: WebSocket, user_id: str) -> None:
        """Bind a verified user_id to an active WebSocket connection."""
        self._ws_users[ws] = user_id

    def disconnect(self, ws: WebSocket) -> None:
        """
        Removes a WebSocket from the active set.

        Safe to call even if the WebSocket is not in the set.
        """
        self._connections.discard(ws)
        self._ws_users.pop(ws, None)
        logger.info("Client disconnected. Total connections: %d", len(self._connections))

    async def broadcast(
        self,
        message: BaseModel | dict[str, Any],
        *,
        user_id: str | None = None,
    ) -> None:
        """
        Sends a JSON-serialized message to active connections (scoped to user_id when set).

        Silently removes any connection that raises an error during send.
        """
        if isinstance(message, BaseModel):
            data = message.model_dump_json()
        else:
            import json
            data = json.dumps(message)

        dead: set[WebSocket] = set()
        for ws in list(self._connections):
            if user_id is not None and self._ws_users.get(ws) != user_id:
                continue
            try:
                await ws.send_text(data)
            except Exception:
                dead.add(ws)

        for ws in dead:
            self.disconnect(ws)


class UserScopedConnectionManager:
    """Adapter that scopes every broadcast from an Orchestrator to a single user_id."""

    def __init__(self, inner: ConnectionManager, user_id: str | None) -> None:
        self._inner = inner
        self._user_id = user_id

    async def broadcast(self, message: BaseModel | dict[str, Any]) -> None:
        await self._inner.broadcast(message, user_id=self._user_id)

    def connection_count(self) -> int:
        """Returns the number of currently active connections."""
        return len(self._connections)


# Module-level singleton shared across the application.
_manager = ConnectionManager()


def get_connection_manager() -> ConnectionManager:
    """FastAPI dependency that returns the shared connection manager."""
    return _manager
