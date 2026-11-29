"""
Verification debt tracker for truthful goal completion.

Adapted from nanobrowser/nanobrowser (Apache-2.0) commit f24c0cb.
Original: src/agent/completion.ts
Changes:
  - Ported from TypeScript to Python for FastAPI orchestrator.
  - Added goal-level verification support alongside mutation-debt clearing.

License: Apache-2.0 — Copyright (c) Nanobrowser Contributors
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MUTATING_ACTIONS = frozenset({
    "click", "fill", "select", "check", "uncheck", "press_key", "navigate",
})
READ_ACTIONS = frozenset({"observe", "extract", "wait_for_state"})


@dataclass
class DebtEntry:
    """An action whose post-execution outcome has not yet been verified."""
    action_type: str
    label: str
    tab_id: int | None
    obs_rev: int


def creates_debt(
    action_type: str,
    status: str,
    effect_verdict: str = "unknown",
    verified: bool | None = None,
) -> bool:
    """Return True if a mutating action's outcome is unseen or unverified."""
    atype = action_type.lower()
    if atype not in MUTATING_ACTIONS:
        return False
    if status in ("failed", "unsupported", "stale", "cancelled"):
        return True
    if effect_verdict == "none" and verified is not True:
        return True
    if verified is False:
        return True
    return False


def clears_debt(
    action_type: str,
    status: str,
    tab_id: int | None,
    obs_rev: int,
    item: DebtEntry,
    effect_verdict: str = "unknown",
) -> bool:
    """Return True if a subsequent observation/action provides newer evidence on the tab."""
    if status in ("failed", "unsupported", "stale", "cancelled"):
        return False
    if item.tab_id is not None and tab_id is not None and tab_id != item.tab_id:
        return False
    atype = action_type.lower()
    if atype in READ_ACTIONS and obs_rev >= item.obs_rev:
        return True
    if effect_verdict == "changed" and obs_rev > item.obs_rev:
        return True
    return False


@dataclass
class CompletionDebt:
    """Tracks open verification debt across steps and blocks premature COMPLETE."""
    open_items: list[DebtEntry] = field(default_factory=list)
    obs_rev: int = 0

    def bump_observation(self, tab_id: int | None = None) -> None:
        """Advance observation revision and clear read-verified debt on that tab."""
        self.obs_rev += 1
        self.open_items = [
            item for item in self.open_items
            if not (item.tab_id is None or tab_id is None or item.tab_id == tab_id)
        ]

    def record(
        self,
        action: dict[str, Any],
        status: str,
        tab_id: int | None,
        effect_verdict: str = "unknown",
        verified: bool | None = None,
    ) -> None:
        """Update debt after one action execution."""
        atype = (action.get("type") or action.get("action") or "").lower()
        if status in ("verified", "executed", "observed") and effect_verdict == "changed":
            self.obs_rev += 1

        # Clear any prior debt that this action/observation satisfies.
        self.open_items = [
            item for item in self.open_items
            if not clears_debt(atype, status, tab_id, self.obs_rev, item, effect_verdict)
        ]

        if creates_debt(atype, status, effect_verdict, verified):
            ref = action.get("ref")
            label = f"{atype}@{ref}" if ref is not None else atype
            self.open_items.append(
                DebtEntry(
                    action_type=atype,
                    label=label,
                    tab_id=tab_id,
                    obs_rev=self.obs_rev,
                )
            )

    def refusal_reason(self) -> str | None:
        """Return a refusal message if COMPLETE should be blocked, else None."""
        if not self.open_items:
            return None
        labels = "; ".join(item.label for item in self.open_items)
        return (
            f"Refused COMPLETE: unverified outcome for {labels}. "
            "Observe or verify the page state before completing."
        )
