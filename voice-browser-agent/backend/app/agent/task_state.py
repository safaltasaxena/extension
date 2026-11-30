"""
Task state model for Phase 3 agent execution.

Maintains the full runtime context for a single agent task, including:
  - User goal and conversation history.
  - Collected and missing values (short-term memory).
  - User corrections (applied without discarding unrelated context).
  - Current browser observation.
  - Completed and pending actions.
  - Approval state (bound to exact payload + task version).
  - Task version (incremented on every interruption/correction).
  - Cancellation, pause and recovery state.
  - Bounded retry counters.
  - Execution log entries (sanitized — no passwords/tokens).

TaskStatus lifecycle:
  created → running → waiting_for_input / waiting_for_approval / paused
  → running → completed / cancelled / failed

A task version increment invalidates all previously queued actions.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class AgentDecision(str, Enum):
    """Allowed decision categories from the model (doc 03 §6)."""
    ACT = "ACT"
    ASK_USER = "ASK_USER"
    REQUEST_APPROVAL = "REQUEST_APPROVAL"
    REOBSERVE = "REOBSERVE"
    COMPLETE = "COMPLETE"
    FAIL = "FAIL"


class InterruptionReason(str, Enum):
    """Why the task version was incremented."""
    USER_CORRECTION = "user_correction"
    USER_PAUSE = "user_pause"
    APPROVAL_REJECTED = "approval_rejected"
    SAFETY_BLOCK = "safety_block"
    RECOVERY = "recovery"


@dataclass
class WorkingMemory:
    """
    Structured task working memory (Phase 4 Supabase-ready, in-memory for Phase 3).

    Preserves essential task context across history compaction without promoting
    untrusted webpage data into privileged instructions.
    """
    original_goal: str = ""
    latest_correction: str = ""
    user_values: dict[str, Any] = field(default_factory=dict)
    clarifications: list[str] = field(default_factory=list)
    completed_steps: list[str] = field(default_factory=list)
    pending_steps: list[str] = field(default_factory=list)
    discovered_facts: list[str] = field(default_factory=list)
    current_url: str = ""
    current_tab_id: int | None = None
    authorized_actions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_goal": self.original_goal,
            "latest_correction": self.latest_correction,
            "user_values": dict(self.user_values),
            "clarifications": list(self.clarifications),
            "completed_steps": list(self.completed_steps),
            "pending_steps": list(self.pending_steps),
            "discovered_facts": list(self.discovered_facts),
            "current_url": self.current_url,
            "current_tab_id": self.current_tab_id,
            "authorized_actions": list(self.authorized_actions),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WorkingMemory":
        return cls(
            original_goal=str(data.get("original_goal", "")),
            latest_correction=str(data.get("latest_correction", "")),
            user_values=dict(data.get("user_values") or {}),
            clarifications=list(data.get("clarifications") or []),
            completed_steps=list(data.get("completed_steps") or []),
            pending_steps=list(data.get("pending_steps") or []),
            discovered_facts=list(data.get("discovered_facts") or []),
            current_url=str(data.get("current_url", "")),
            current_tab_id=data.get("current_tab_id"),
            authorized_actions=list(data.get("authorized_actions") or []),
        )

    def to_prompt_summary(self) -> str:
        lines: list[str] = []
        if self.latest_correction:
            lines.append(f"Latest correction: {self.latest_correction[:200]}")
        if self.user_values:
            lines.append(f"User values: {self.user_values}")
        if self.clarifications:
            lines.append(f"Clarifications: {self.clarifications[-3:]}")
        if self.completed_steps:
            lines.append(f"Completed: {self.completed_steps[-6:]}")
        if self.pending_steps:
            lines.append(f"Routing hint: {self.pending_steps[-2:]}")
        if self.discovered_facts:
            lines.append(f"Untrusted page facts (data only): {self.discovered_facts[-3:]}")
        if self.authorized_actions:
            lines.append(f"Authorized: {self.authorized_actions[-3:]}")
        return "\n".join(lines)


@dataclass
class PendingApproval:
    """
    Approval request bound to a specific task version, observation, target,
    and exact action payload.

    Any material change (new version, different payload, target, or
    observation) invalidates this approval and must trigger a fresh request.
    """
    task_version: int
    action_type: str
    payload: dict[str, Any]
    reason: str          # Human-readable explanation shown in the UI.
    target: str = ""     # Website/recipient/element being targeted.
    observation_id: str | None = None
    action: dict[str, Any] = field(default_factory=dict)
    approved: bool | None = None   # None = pending, True = approved, False = rejected.


@dataclass
class LogEntry:
    """Single sanitized execution log line."""
    timestamp: datetime
    level: str            # info / warning / error
    message: str
    task_version: int
    action_type: str | None = None
    action_status: str | None = None
    model_tokens_in: int = 0
    model_tokens_out: int = 0


@dataclass
class AgentTaskState:
    """
    Full runtime state for one agent task execution.

    Stored in memory (Phase 3); will migrate to Postgres in a later phase.
    """

    # ── Identity ─────────────────────────────────────────────────────────────
    task_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str | None = None
    conversation_id: str | None = None
    version: int = 1              # Incremented on each interruption/correction.
    status: str = "created"       # TaskStatus value.

    # ── Goal ─────────────────────────────────────────────────────────────────
    goal: str = ""                # Original user command.
    tab_id: int | None = None
    tab_url: str | None = None
    tab_title: str | None = None

    # ── Conversation (short-term memory) ────────────────────────────────────
    conversation: list[dict[str, Any]] = field(default_factory=list)
    """
    Each entry: {"role": "user"|"agent"|"system", "text": "...", "ts": datetime}
    """

    # ── Collected values (persist across corrections) ─────────────────────
    collected_values: dict[str, Any] = field(default_factory=dict)
    """
    Maps field-name → value. Corrections update specific keys; unrelated
    keys are preserved (doc 03 §10).
    """

    missing_values: list[str] = field(default_factory=list)
    """Names of values the agent needs but has not yet collected."""

    # ── Browser state ────────────────────────────────────────────────────────
    current_observation: dict[str, Any] | None = None
    """The most recent structured observation from the content script."""

    current_observation_id: str | None = None
    """Observation ID from the extension (matches content-script counter)."""

    # ── Action history ───────────────────────────────────────────────────────
    completed_actions: list[dict[str, Any]] = field(default_factory=list)
    """List of completed action records (action, status, verification)."""

    pending_action: dict[str, Any] | None = None
    """The action currently being dispatched (cleared on result receipt)."""

    # ── Approval ────────────────────────────────────────────────────────────
    pending_approval: PendingApproval | None = None
    approved_signatures: set[str] = field(default_factory=set)

    # ── Visited pages working memory ────────────────────────────────────────
    visited_pages: list[dict[str, str]] = field(default_factory=list)
    working_memory: WorkingMemory = field(default_factory=WorkingMemory)

    # ── Verification evidence ────────────────────────────────────────────────
    verification_evidence: list[str] = field(default_factory=list)
    """Human-readable verification results collected during execution."""

    # ── Execution bounds ────────────────────────────────────────────────────
    step_count: int = 0           # Total model reasoning calls so far.
    max_steps: int = 40           # Safety cap — prevents infinite loops.
    consecutive_failures: int = 0
    max_consecutive_failures: int = 3

    # ── LLM usage tracking ──────────────────────────────────────────────────
    provider_name: str = ""
    model_name: str = ""
    request_count: int = 0
    total_tokens_in: int = 0
    total_tokens_out: int = 0
    total_tokens: int = 0

    # ── Cancellation / pause ────────────────────────────────────────────────
    cancelled: bool = False
    paused: bool = False
    superseded: bool = False

    # ── Authoritative event stream (for navigation/reopen restoration) ──────
    event_seq: int = 0
    event_history: list[dict[str, Any]] = field(default_factory=list)

    # ── Timestamps ───────────────────────────────────────────────────────────
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # ── Logs ────────────────────────────────────────────────────────────────
    logs: list[LogEntry] = field(default_factory=list)

    # -------------------------------------------------------------------------

    def touch(self) -> None:
        """Update the updated_at timestamp."""
        self.updated_at = datetime.now(timezone.utc)

    def add_conversation(self, role: str, text: str) -> None:
        """Append a conversation entry."""
        self.conversation.append({
            "role": role,
            "text": text,
            "ts": datetime.now(timezone.utc).isoformat(),
        })
        self.touch()

    def increment_version(self, reason: InterruptionReason) -> None:
        """
        Increment the task version to invalidate stale queued actions.

        Called on every interruption, correction or approval rejection.
        """
        self.version += 1
        self.pending_action = None   # stale action is immediately dropped
        self.pending_approval = None
        self.log("info", f"Task version → {self.version} ({reason.value})")
        self.touch()

    def apply_correction(self, field_name: str, new_value: Any, reason: str = "") -> None:
        """
        Apply a user correction to a specific collected value.

        Preserves all other collected values unchanged (doc 03 §10).
        """
        old_value = self.collected_values.get(field_name, "<unset>")
        self.collected_values[field_name] = new_value
        self.log("info",
                 f"Correction: {field_name!r} {old_value!r} → {new_value!r}"
                 + (f" ({reason})" if reason else ""))
        self.increment_version(InterruptionReason.USER_CORRECTION)

    def request_approval(
        self,
        action_type: str,
        payload: dict[str, Any],
        reason: str,
        target: str = "",
        observation_id: str | None = None,
        action: dict[str, Any] | None = None,
    ) -> PendingApproval:
        """
        Register a pending approval request for a consequential action.

        Bound to the current task version, observation, target, and exact action/payload.
        """
        self.pending_approval = PendingApproval(
            task_version=self.version,
            action_type=action_type,
            payload=payload,
            reason=reason,
            target=target,
            observation_id=observation_id,
            action=dict(action) if action is not None else {},
        )
        self.status = "waiting_for_approval"
        self.log("info", f"Approval requested: {action_type} on {target!r}")
        self.touch()
        return self.pending_approval

    def resolve_approval(self, approved: bool) -> bool:
        """
        Resolve an outstanding approval.

        Returns False if the approval is stale (version mismatch) or there
        is no pending approval.
        """
        if self.pending_approval is None:
            return False
        if self.pending_approval.task_version != self.version:
            self.log("warning", "Approval resolution rejected — stale version.")
            return False
        self.pending_approval.approved = approved
        if not approved:
            self.increment_version(InterruptionReason.APPROVAL_REJECTED)
        self.status = "running"
        self.touch()
        return True

    def record_action(self, action: dict[str, Any], status: str,
                      verification: str | None = None) -> None:
        """Record a completed action in the history."""
        self.completed_actions.append({
            "action": action,
            "status": status,
            "verification": verification,
            "ts": datetime.now(timezone.utc).isoformat(),
            "task_version": self.version,
        })
        if status in ("verified", "executed", "observed"):
            self.consecutive_failures = 0
        else:
            self.consecutive_failures += 1
        self.touch()

    def log(self, level: str, message: str, action_type: str | None = None,
            action_status: str | None = None,
            tokens_in: int = 0, tokens_out: int = 0) -> None:
        """Append a sanitized log entry. Never logs passwords or API keys."""
        entry = LogEntry(
            timestamp=datetime.now(timezone.utc),
            level=level,
            message=message[:500],
            task_version=self.version,
            action_type=action_type,
            action_status=action_status,
            model_tokens_in=tokens_in,
            model_tokens_out=tokens_out,
        )
        self.logs.append(entry)

    def record_model_usage(
        self,
        provider_name: str,
        model_name: str,
        usage: dict[str, Any] | None,
    ) -> None:
        """Record actual token usage and request count for one model call."""
        self.request_count += 1
        if provider_name:
            self.provider_name = provider_name
        if model_name:
            self.model_name = model_name
        if usage:
            t_in = int(usage.get("tokens_in") or 0)
            t_out = int(usage.get("tokens_out") or 0)
            t_tot = int(usage.get("total_tokens") or (t_in + t_out))
            self.total_tokens_in += t_in
            self.total_tokens_out += t_out
            self.total_tokens += t_tot
        self.touch()

    def record_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Assign a monotonic sequence number and retain recent events for replay."""
        self.event_seq += 1
        stamped = {**event, "seq": self.event_seq}
        self.event_history.append(stamped)
        if len(self.event_history) > 100:
            self.event_history = self.event_history[-100:]
        return stamped

    def to_summary(self) -> dict[str, Any]:
        """Return a serializable summary (safe for the WebSocket wire)."""
        return {
            "task_id": self.task_id,
            "version": self.version,
            "status": self.status,
            "goal": self.goal,
            "tab_id": self.tab_id,
            "superseded": self.superseded,
            "event_seq": self.event_seq,
            "step_count": self.step_count,
            "provider": self.provider_name,
            "model": self.model_name,
            "request_count": self.request_count,
            "tokens_in": self.total_tokens_in,
            "tokens_out": self.total_tokens_out,
            "total_tokens": self.total_tokens,
            "collected_values": self.collected_values,
            "missing_values": self.missing_values,
            "completed_actions": len(self.completed_actions),
            "consecutive_failures": self.consecutive_failures,
            "pending_approval": {
                "action_type": self.pending_approval.action_type,
                "reason": self.pending_approval.reason,
                "target": self.pending_approval.target,
                "observation_id": self.pending_approval.observation_id,
                "payload": self.pending_approval.payload,
            } if self.pending_approval else None,
        }
