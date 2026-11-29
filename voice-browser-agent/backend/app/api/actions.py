"""
Diagnostic HTTP endpoints for browser observation and action execution.

Responsibilities:
- POST /diag/observe:  request a page observation from the active tab.
- POST /diag/execute:  execute a validated action on the active tab.
- GET  /diag/observations/latest:  return the most recent observation.

These endpoints are development-only diagnostic tools. They relay requests
through the WebSocket connection manager to the Chrome extension and store
results in memory for inspection.

Production agent loops will use WebSocket messages directly.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from app.agent.observation import (
    ActionRequest,
    ActionResult,
    ActionStatus,
    ActionType,
    ObservationResponse,
)

logger = logging.getLogger("vba.diag")

router = APIRouter(prefix="/diag", tags=["diagnostics"])

# ---------------------------------------------------------------------------
# In-memory observation store (development only, single latest)
# ---------------------------------------------------------------------------

_latest_observation: ObservationResponse | None = None
_latest_action_result: ActionResult | None = None


def store_observation(obs: ObservationResponse) -> None:
    """Store an observation received from the extension via WebSocket."""
    global _latest_observation
    _latest_observation = obs
    logger.info("Stored observation #%s", obs.observation_id)


def store_action_result(result: ActionResult) -> None:
    """Store an action result received from the extension via WebSocket."""
    global _latest_action_result
    _latest_action_result = result
    logger.info("Stored action result: %s/%s", result.action, result.status)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/observations/latest",
    response_model=ObservationResponse | None,
    summary="Get latest observation",
)
async def get_latest_observation() -> ObservationResponse | None:
    """
    Returns the most recent page observation stored in memory.

    Returns None if no observation has been received yet.
    """
    return _latest_observation


@router.get(
    "/actions/latest",
    response_model=ActionResult | None,
    summary="Get latest action result",
)
async def get_latest_action_result() -> ActionResult | None:
    """
    Returns the most recent action result stored in memory.

    Returns None if no action has been executed yet.
    """
    return _latest_action_result


@router.post(
    "/observe",
    response_model=dict[str, Any],
    summary="Request observation from active tab",
)
async def request_observation() -> dict[str, Any]:
    """
    Enqueue an observation request to be sent to the extension.

    The actual observation is delivered asynchronously via WebSocket.
    This endpoint returns a confirmation that the request was queued.
    The side panel or GET /diag/observations/latest can retrieve the result.
    """
    from app.services.connection_manager import get_connection_manager

    manager = get_connection_manager()
    if manager.connection_count() == 0:
        raise HTTPException(
            status_code=503,
            detail="No WebSocket clients connected. Start the extension first.",
        )
    await manager.broadcast({
        "type": "REQUEST_OBSERVATION",
    })
    return {"queued": True, "message": "Observation request sent to extension."}


@router.post(
    "/execute",
    response_model=dict[str, Any],
    summary="Execute a validated action",
)
async def execute_action(request: ActionRequest) -> dict[str, Any]:
    """
    Enqueue an action execution request to be sent to the extension.

    The action is validated here (schema level) and again in the content
    script (staleness, element existence). The result is delivered
    asynchronously via WebSocket.
    """
    from app.services.connection_manager import get_connection_manager

    manager = get_connection_manager()
    if manager.connection_count() == 0:
        raise HTTPException(
            status_code=503,
            detail="No WebSocket clients connected. Start the extension first.",
        )
    await manager.broadcast({
        "type": "REQUEST_ACTION",
        "action": {
            "type": request.action.value,
            "ref": request.ref,
            "observationId": request.observation_id,
            "params": request.params,
        },
        "tabId": request.tab_id,
    })
    return {
        "queued": True,
        "action": request.action.value,
        "message": f"Action '{request.action.value}' request sent to extension.",
    }
