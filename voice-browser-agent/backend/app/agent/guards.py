"""
Loop and no-effect guards for Phase 3 agent execution.

Adapted from nanobrowser/nanobrowser (Apache-2.0) commit f24c0cb.
Original: src/agent/guards.ts
Changes:
  - Ported from TypeScript to Python for FastAPI orchestrator.
  - Adapted tool signature extraction to our typed action dict schema.

License: Apache-2.0 — Copyright (c) Nanobrowser Contributors
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

REPEAT_WINDOW = 6
REPEAT_LIMIT = 3
NO_EFFECT_NUDGE = 2
NO_EFFECT_STOP = 3
ERROR_STOP = 5

NO_EFFECT_ACTIONS = frozenset({"click", "fill", "select", "check", "uncheck", "press_key"})


@dataclass
class GuardVerdict:
    """Outcome of recording one action against loop/no-effect guards."""
    nudge: str | None = None
    stop: str | None = None
    guard: str | None = None  # "errors" | "no_effect"


def _target_key(action: dict[str, Any]) -> str | None:
    ref = action.get("ref")
    if ref is not None:
        return f"ref:{ref}"
    params = action.get("params") or {}
    if params.get("url"):
        return f"url:{params['url']}"
    return None


def action_signature(
    action: dict[str, Any],
    effect_verdict: str,
    status: str,
) -> str:
    """Deterministic signature of an action call + its observed outcome."""
    atype = action.get("type") or action.get("action", "")
    key_args = {
        "ref": action.get("ref"),
        "params": action.get("params") or {},
    }
    outcome = effect_verdict if status in ("verified", "executed", "observed") else status
    return f"{atype} {json.dumps(key_args, sort_keys=True)} -> {outcome}"


@dataclass
class Guards:
    """Tracks recent action signatures and consecutive no-effect / error streaks."""
    recent: list[str] = field(default_factory=list)
    no_effect: dict[str, int] = field(default_factory=dict)
    errors_in_row: int = 0

    def record(
        self,
        action: dict[str, Any],
        status: str,
        effect_verdict: str = "unknown",
        signals: list[str] | None = None,
    ) -> GuardVerdict:
        """Record one action outcome and return a nudge or stop verdict if triggered."""
        is_error = status in ("failed", "unsupported", "stale")
        sig = action_signature(action, effect_verdict, status)
        self.recent = (self.recent + [sig])[-REPEAT_WINDOW:]

        self.errors_in_row = (self.errors_in_row + 1) if is_error else 0
        if self.errors_in_row >= ERROR_STOP:
            return GuardVerdict(
                stop=f"{ERROR_STOP} calls in a row failed.",
                guard="errors",
            )

        atype = (action.get("type") or action.get("action") or "").lower()
        key = _target_key(action) if atype in NO_EFFECT_ACTIONS else None
        if key and not is_error and effect_verdict == "none":
            count = self.no_effect.get(key, 0) + 1
            self.no_effect[key] = count
            if count >= NO_EFFECT_STOP:
                return GuardVerdict(
                    stop=f"{atype} on the same target had no effect {count} times.",
                    guard="no_effect",
                )
            if count >= NO_EFFECT_NUDGE:
                sig_text = " · ".join(signals or []) or "no DOM/URL change"
                return GuardVerdict(
                    nudge=(
                        f"{atype} on {key} had no effect {count} times ({sig_text}). "
                        "Try another approach or ask the user."
                    )
                )
        elif key and not is_error and effect_verdict == "changed":
            self.no_effect.pop(key, None)

        repeats = sum(1 for r in self.recent if r == sig)
        if repeats >= REPEAT_LIMIT:
            return GuardVerdict(
                nudge=(
                    f"Repeated the exact same call and outcome {repeats} times in the last "
                    f"{REPEAT_WINDOW} steps. Try something else or ask the user."
                )
            )

        return GuardVerdict()
