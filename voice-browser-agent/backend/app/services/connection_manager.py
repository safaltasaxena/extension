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

    async def connect(self, ws: WebSocket) -> None:
        """
        Accepts a new WebSocket connection and registers it.

        @param ws: The incoming WebSocket from FastAPI.
        """
        await ws.accept()
        self._connections.add(ws)
        logger.info("Client connected. Total connections: %d", len(self._connections))

    def disconnect(self, ws: WebSocket) -> None:
        """
        Removes a WebSocket from the active set.

        Safe to call even if the WebSocket is not in the set.
        """
        self._connections.discard(ws)
        logger.info("Client disconnected. Total connections: %d", len(self._connections))

    async def broadcast(self, message: BaseModel | dict[str, Any]) -> None:
        """
        Sends a JSON-serialized message to all active connections.

        Silently removes any connection that raises an error during send.

        @param message: Pydantic model or plain dict to send.
        """
        if isinstance(message, BaseModel):
            data = message.model_dump_json()
        else:
            import json
            data = json.dumps(message)

        dead: set[WebSocket] = set()
        for ws in self._connections:
            try:
                await ws.send_text(data)
            except Exception:
                dead.add(ws)

        for ws in dead:
            self.disconnect(ws)

    def connection_count(self) -> int:
        """Returns the number of currently active connections."""
        return len(self._connections)


# Module-level singleton shared across the application.
_manager = ConnectionManager()


def get_connection_manager() -> ConnectionManager:
    """FastAPI dependency that returns the shared connection manager."""
    return _manager
