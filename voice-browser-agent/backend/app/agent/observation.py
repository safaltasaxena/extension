"""
Pydantic schemas for browser observations and action execution.

Responsibilities:
- Define the ActionType enum covering the Phase 2 action contract.
- Define the ActionStatus enum for structured action results.
- Define request and response models for observations and actions.
- Provide validation for action parameters and observation staleness.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ActionType(str, Enum):
    """Supported browser action primitives."""
    OBSERVE = "observe"
    CLICK = "click"
    FILL = "fill"
    SELECT = "select"
    CHECK = "check"
    UNCHECK = "uncheck"
    SCROLL = "scroll"
    PRESS_KEY = "press_key"
    NAVIGATE = "navigate"
    SWITCH_TAB = "switch_tab"
    WAIT_FOR_STATE = "wait_for_state"
    EXTRACT = "extract"
    FIND_ELEMENTS = "find_elements"
    READ_PAGE = "read_page"
    GET_LINKS = "get_links"
    GO_BACK = "go_back"


class ActionStatus(str, Enum):
    """
    Outcome status of a dispatched action.

    - attempted:   action was sent but no verification performed.
    - executed:    action ran successfully but effect not verified.
    - observed:    observation-only action completed.
    - verified:    action ran and the expected effect was confirmed.
    - failed:      action could not be executed.
    - unsupported: action type is not implemented.
    - stale:       observation ID no longer matches (page changed).
    - cancelled:   action was cancelled before completion.
    """
    ATTEMPTED = "attempted"
    EXECUTED = "executed"
    OBSERVED = "observed"
    VERIFIED = "verified"
    FAILED = "failed"
    UNSUPPORTED = "unsupported"
    STALE = "stale"
    CANCELLED = "cancelled"


class ActionRequest(BaseModel):
    """Validated request to execute a browser action."""

    action: ActionType = Field(
        description="The type of browser action to execute.",
    )
    ref: int | None = Field(
        default=None,
        description="Element reference ID from the observation. Required for "
                    "element-targeted actions (click, fill, select, etc.).",
    )
    observation_id: str | int | None = Field(
        default=None,
        description="Observation snapshot ID to validate staleness. Required "
                    "for element-targeted actions.",
    )
    tab_id: int | None = Field(
        default=None,
        description="Chrome tab ID to target. Uses active tab if omitted.",
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Action-specific parameters (e.g. value for fill, "
                    "url for navigate, key for press_key).",
    )


class ActionVerification(BaseModel):
    """Observable effect check after action execution."""

    verified: bool = Field(description="Whether the expected effect was confirmed.")
    expected: str | None = Field(default=None, description="What was expected.")
    actual: str | None = Field(default=None, description="What was observed.")
    detail: str | None = Field(default=None, description="Additional context.")


class ActionResult(BaseModel):
    """Structured result returned after action dispatch."""

    status: ActionStatus = Field(description="Outcome status of the action.")
    action: ActionType = Field(description="The action that was attempted.")
    ref: int | None = Field(default=None, description="Targeted element ref.")
    result: dict[str, Any] = Field(
        default_factory=dict,
        description="Action-specific output data.",
    )
    error: str | None = Field(
        default=None,
        description="Error message if the action failed.",
    )
    verification: ActionVerification | None = Field(
        default=None,
        description="Post-action effect verification, if applicable.",
    )
    observation_id: str | int | None = Field(
        default=None,
        description="Observation ID after action (fresh snapshot).",
    )


class ObservationResponse(BaseModel):
    """Structured page observation returned from the content script."""

    observation_id: str | int = Field(description="Observation snapshot ID.")
    tab_id: int | None = Field(default=None, description="Source tab ID.")
    url: str | None = Field(default=None, description="Page URL at observation time.")
    title: str | None = Field(default=None, description="Page title.")
    compact: str = Field(
        description="LLM-friendly compact text representation of the page.",
    )
    structured: dict[str, Any] = Field(
        default_factory=dict,
        description="Full structured observation (headings, elements, etc.).",
    )
