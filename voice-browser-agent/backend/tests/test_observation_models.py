"""
Unit tests for Phase 2 observation and action Pydantic models.

Tests:
- ActionType enum values and membership.
- ActionStatus enum values and membership.
- ActionRequest validation (required fields, type coercion).
- ActionResult schema construction and defaults.
- ObservationResponse schema construction.
- ActionVerification model.
"""
import pytest

from app.agent.observation import (
    ActionRequest,
    ActionResult,
    ActionStatus,
    ActionType,
    ActionVerification,
    ObservationResponse,
)


# ---------------------------------------------------------------------------
# ActionType enum
# ---------------------------------------------------------------------------

class TestActionType:
    """Tests for the ActionType enumeration."""

    def test_all_action_types_present(self) -> None:
        expected = {
            "observe", "click", "fill", "select", "check", "uncheck",
            "scroll", "press_key", "navigate", "switch_tab",
            "wait_for_state", "extract",
            "find_elements", "read_page", "get_links", "go_back",
        }
        actual = {t.value for t in ActionType}
        assert actual == expected

    def test_action_type_count(self) -> None:
        assert len(ActionType) == 16

    def test_action_type_string_value(self) -> None:
        assert ActionType.CLICK == "click"
        assert ActionType.FILL == "fill"
        assert ActionType.NAVIGATE == "navigate"

    def test_action_type_from_string(self) -> None:
        assert ActionType("observe") is ActionType.OBSERVE
        assert ActionType("press_key") is ActionType.PRESS_KEY

    def test_invalid_action_type_raises(self) -> None:
        with pytest.raises(ValueError):
            ActionType("delete_everything")


# ---------------------------------------------------------------------------
# ActionStatus enum
# ---------------------------------------------------------------------------

class TestActionStatus:
    """Tests for the ActionStatus enumeration."""

    def test_all_statuses_present(self) -> None:
        expected = {
            "attempted", "executed", "observed", "verified",
            "failed", "unsupported", "stale", "cancelled",
        }
        actual = {s.value for s in ActionStatus}
        assert actual == expected

    def test_status_count(self) -> None:
        assert len(ActionStatus) == 8

    def test_status_from_string(self) -> None:
        assert ActionStatus("stale") is ActionStatus.STALE
        assert ActionStatus("cancelled") is ActionStatus.CANCELLED

    def test_invalid_status_raises(self) -> None:
        with pytest.raises(ValueError):
            ActionStatus("pending")


# ---------------------------------------------------------------------------
# ActionRequest model
# ---------------------------------------------------------------------------

class TestActionRequest:
    """Tests for ActionRequest validation."""

    def test_minimal_request(self) -> None:
        req = ActionRequest(action=ActionType.OBSERVE)
        assert req.action == ActionType.OBSERVE
        assert req.ref is None
        assert req.observation_id is None
        assert req.tab_id is None
        assert req.params == {}

    def test_full_request(self) -> None:
        req = ActionRequest(
            action=ActionType.FILL,
            ref=5,
            observation_id=42,
            tab_id=123,
            params={"value": "hello"},
        )
        assert req.action == ActionType.FILL
        assert req.ref == 5
        assert req.observation_id == 42
        assert req.tab_id == 123
        assert req.params == {"value": "hello"}

    def test_string_action_coerced(self) -> None:
        req = ActionRequest(action="click")
        assert req.action is ActionType.CLICK

    def test_invalid_action_rejected(self) -> None:
        with pytest.raises(Exception):
            ActionRequest(action="invalid_action")

    def test_params_default_empty(self) -> None:
        req = ActionRequest(action="observe")
        assert req.params == {}


# ---------------------------------------------------------------------------
# ActionResult model
# ---------------------------------------------------------------------------

class TestActionResult:
    """Tests for ActionResult construction."""

    def test_minimal_result(self) -> None:
        result = ActionResult(
            status=ActionStatus.EXECUTED,
            action=ActionType.CLICK,
        )
        assert result.status == ActionStatus.EXECUTED
        assert result.action == ActionType.CLICK
        assert result.error is None
        assert result.verification is None
        assert result.result == {}

    def test_failed_result_with_error(self) -> None:
        result = ActionResult(
            status=ActionStatus.FAILED,
            action=ActionType.FILL,
            ref=3,
            error="Element not found",
        )
        assert result.status == ActionStatus.FAILED
        assert result.error == "Element not found"
        assert result.ref == 3

    def test_verified_result_with_verification(self) -> None:
        verification = ActionVerification(
            verified=True,
            expected="hello",
            actual="hello",
        )
        result = ActionResult(
            status=ActionStatus.VERIFIED,
            action=ActionType.FILL,
            ref=7,
            verification=verification,
        )
        assert result.verification.verified is True
        assert result.verification.expected == "hello"

    def test_result_serialization(self) -> None:
        result = ActionResult(
            status=ActionStatus.OBSERVED,
            action=ActionType.OBSERVE,
            observation_id=10,
        )
        data = result.model_dump()
        assert data["status"] == "observed"
        assert data["action"] == "observe"
        assert data["observation_id"] == 10


# ---------------------------------------------------------------------------
# ObservationResponse model
# ---------------------------------------------------------------------------

class TestObservationResponse:
    """Tests for ObservationResponse construction."""

    def test_minimal_observation(self) -> None:
        obs = ObservationResponse(
            observation_id=1,
            compact="[heading] Test Page",
        )
        assert obs.observation_id == 1
        assert obs.compact == "[heading] Test Page"
        assert obs.structured == {}
        assert obs.tab_id is None

    def test_full_observation(self) -> None:
        obs = ObservationResponse(
            observation_id=42,
            tab_id=5,
            url="https://example.com",
            title="Example",
            compact="[heading] Example",
            structured={
                "headings": [{"level": 1, "text": "Example"}],
                "elements": [{"ref": 1, "tag": "input"}],
            },
        )
        assert obs.observation_id == 42
        assert obs.tab_id == 5
        assert obs.url == "https://example.com"
        assert obs.structured["headings"][0]["text"] == "Example"

    def test_observation_serialization(self) -> None:
        obs = ObservationResponse(
            observation_id=1,
            compact="test",
        )
        data = obs.model_dump()
        assert "observation_id" in data
        assert "compact" in data
        assert data["structured"] == {}


# ---------------------------------------------------------------------------
# ActionVerification model
# ---------------------------------------------------------------------------

class TestActionVerification:
    """Tests for ActionVerification model."""

    def test_verified_true(self) -> None:
        v = ActionVerification(verified=True, expected="x", actual="x")
        assert v.verified is True

    def test_verified_false(self) -> None:
        v = ActionVerification(
            verified=False,
            expected="hello",
            actual="world",
            detail="Value mismatch",
        )
        assert v.verified is False
        assert v.detail == "Value mismatch"

    def test_defaults(self) -> None:
        v = ActionVerification(verified=True)
        assert v.expected is None
        assert v.actual is None
        assert v.detail is None
