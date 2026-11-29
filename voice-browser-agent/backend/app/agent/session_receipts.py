"""
Session-scoped verified action & task receipts (Phase 3 -> Phase 4 Supabase-ready).

Stores independently verified task outcomes and sanitized action evidence so
subsequent commands in the same session can answer "What did you just submit?"
or continue multi-task workflows accurately without blindly copying raw
collected_values or equating a button click with confirmed submission.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from app.agent.safety import sanitize_for_log


@dataclass
class ActionReceipt:
    """Verified record of a single dispatched browser action."""
    task_id: str
    action_type: str
    target_url: str | None
    element_label: str | None
    params: dict[str, Any]          # sanitized via sanitize_for_log()
    outcome: str                    # "verified" | "executed" | "failed" | "stale" | "unknown"
    effect: str                     # "changed" | "none" | "unknown"
    verification_detail: str = ""
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "action_type": self.action_type,
            "target_url": self.target_url,
            "element_label": self.element_label,
            "params": dict(self.params),
            "outcome": self.outcome,
            "effect": self.effect,
            "verification_detail": self.verification_detail,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ActionReceipt":
        return cls(
            task_id=str(data.get("task_id", "")),
            action_type=str(data.get("action_type", "")),
            target_url=data.get("target_url"),
            element_label=data.get("element_label"),
            params=dict(data.get("params") or {}),
            outcome=str(data.get("outcome", "unknown")),
            effect=str(data.get("effect", "unknown")),
            verification_detail=str(data.get("verification_detail", "")),
            timestamp=float(data.get("timestamp", 0.0)),
        )


@dataclass
class TaskReceipt:
    """Verified summary of a completed, failed, interrupted, or cancelled task."""
    task_id: str
    goal: str
    outcome: str                    # "success" | "failure" | "partial" | "cancelled" | "interrupted"
    actions: list[ActionReceipt]
    submission_confirmed: bool = False
    confirmation_evidence: str = ""
    final_url: str | None = None
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "goal": self.goal,
            "outcome": self.outcome,
            "actions": [a.to_dict() for a in self.actions],
            "submission_confirmed": self.submission_confirmed,
            "confirmation_evidence": self.confirmation_evidence,
            "final_url": self.final_url,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskReceipt":
        return cls(
            task_id=str(data.get("task_id", "")),
            goal=str(data.get("goal", "")),
            outcome=str(data.get("outcome", "unknown")),
            actions=[ActionReceipt.from_dict(a) for a in (data.get("actions") or [])],
            submission_confirmed=bool(data.get("submission_confirmed", False)),
            confirmation_evidence=str(data.get("confirmation_evidence", "")),
            final_url=data.get("final_url"),
            timestamp=float(data.get("timestamp", 0.0)),
        )


_SENSITIVE_PARAM_KEYS = ("password", "passwd", "secret", "token", "api_key", "auth", "pin", "cvv", "ssn", "otp")


def _redact_params(raw_params: Any) -> dict[str, Any]:
    if not isinstance(raw_params, dict):
        return {}
    cleaned: dict[str, Any] = {}
    for k, v in raw_params.items():
        if any(sk in str(k).lower() for sk in _SENSITIVE_PARAM_KEYS):
            cleaned[k] = "[REDACTED]"
        elif isinstance(v, dict):
            cleaned[k] = _redact_params(v)
        else:
            cleaned[k] = sanitize_for_log(str(v)) if isinstance(v, str) else v
    return cleaned


def build_task_receipt(
    state: Any,
    outcome: str,
    final_url: str | None = None,
) -> TaskReceipt:
    """Build a sanitized TaskReceipt from an AgentTaskState."""
    action_receipts: list[ActionReceipt] = []
    submission_confirmed = False
    confirmation_evidence = ""

    for entry in getattr(state, "completed_actions", []) or []:
        act = entry.get("action") or {}
        act_type = str(act.get("type") or act.get("action") or "unknown")
        raw_params = act.get("params") or {}
        safe_params = _redact_params(raw_params)
        status = str(entry.get("status") or "unknown")
        if status not in ("verified", "executed", "failed", "stale", "unknown"):
            status = "unknown"
        detail = str(entry.get("verification") or "")[:200]
        label = str(entry.get("element_label") or act.get("element") or "") or None
        effect = str(entry.get("effect") or ("changed" if status == "verified" else "unknown"))

        # Distinguish clicking Submit from confirmed submission evidence.
        if act_type == "click" and status in ("verified", "executed"):
            detail_low = detail.lower()
            if any(k in detail_low for k in ("submitted", "thank you", "received", "confirmed", "success")):
                submission_confirmed = True
                confirmation_evidence = detail

        action_receipts.append(ActionReceipt(
            task_id=state.task_id,
            action_type=act_type,
            target_url=final_url or getattr(state, "tab_url", None),
            element_label=label,
            params=safe_params,
            outcome=status,
            effect=effect,
            verification_detail=detail,
        ))

    # Also check verification_evidence for confirmation banners captured on the page.
    for ev in reversed(getattr(state, "verification_evidence", []) or []):
        ev_str = str(ev)
        if any(k in ev_str.lower() for k in ("submitted", "thank you", "received", "confirmed")):
            submission_confirmed = True
            if not confirmation_evidence:
                confirmation_evidence = ev_str[:200]
            break

    return TaskReceipt(
        task_id=state.task_id,
        goal=state.goal,
        outcome=outcome,
        actions=action_receipts,
        submission_confirmed=submission_confirmed,
        confirmation_evidence=confirmation_evidence,
        final_url=final_url,
    )


class SessionReceiptStore:
    """In-memory, session-scoped store of verified task receipts (isolated per session)."""

    def __init__(self, max_tasks: int = 20) -> None:
        self._tasks: list[TaskReceipt] = []
        self._max_tasks = max_tasks

    def record_task(self, receipt: TaskReceipt) -> None:
        # Replace existing receipt for same task_id if updated (e.g. interrupted -> completed)
        self._tasks = [t for t in self._tasks if t.task_id != receipt.task_id]
        self._tasks.append(receipt)
        if len(self._tasks) > self._max_tasks:
            self._tasks = self._tasks[-self._max_tasks:]

    def get_relevant_receipts(
        self,
        goal: str = "",
        current_url: str | None = None,
        limit: int = 3,
    ) -> list[TaskReceipt]:
        """Return only the most relevant recent receipts for the current URL/goal."""
        if not self._tasks:
            return []
        goal_tokens = {w for w in goal.lower().split() if len(w) > 3}
        scored: list[tuple[int, int, TaskReceipt]] = []
        for idx, t in enumerate(self._tasks):
            score = 0
            if current_url and t.final_url and t.final_url == current_url:
                score += 3
            if goal_tokens and any(tok in t.goal.lower() for tok in goal_tokens):
                score += 2
            # Always favor recency as tie-breaker
            scored.append((score, idx, t))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        chosen = [item[2] for item in scored[:limit]]
        # Return in chronological order
        chosen.sort(key=lambda r: r.timestamp)
        return chosen

    def get_context_summary(
        self,
        goal: str = "",
        current_url: str | None = None,
        max_chars: int = 900,
    ) -> str:
        """Render a sanitized, non-authoritative summary of recent verified receipts."""
        receipts = self.get_relevant_receipts(goal=goal, current_url=current_url, limit=3)
        if not receipts:
            return ""
        lines: list[str] = []
        for t in receipts:
            act_parts: list[str] = []
            for a in t.actions[-6:]:
                lbl = a.element_label or a.action_type
                val = a.params.get("value") if isinstance(a.params, dict) else None
                if val is not None and str(val) != "[REDACTED]":
                    act_parts.append(f"{a.action_type}({lbl}={str(val)[:40]}):{a.outcome}")
                else:
                    act_parts.append(f"{a.action_type}({lbl}):{a.outcome}")
            sub_note = (
                f" | submission_confirmed=True ({t.confirmation_evidence[:80]})"
                if t.submission_confirmed
                else " | submission_confirmed=False"
            )
            lines.append(
                f"Prior task '{t.goal[:70]}' [{t.outcome}, url={t.final_url or '?'}]{sub_note}; "
                f"actions=[{', '.join(act_parts)}]"
            )
        return "\n".join(lines)[:max_chars]
