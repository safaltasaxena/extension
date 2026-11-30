"""
Phase 4.6: Application-level per-user rate limiting and concurrency controls.

Note: In-memory implementation is instance-local; deploy with a single backend
instance initially (documented in PHASE4_IMPLEMENTATION_REPORT.md).
"""
from __future__ import annotations

import time
from collections import defaultdict, deque


class UserRateLimiter:
    """Sliding-window per-user rate limiter + active task cap."""

    def __init__(self, max_requests_per_minute: int = 30, max_concurrent_tasks: int = 1) -> None:
        self.max_rpm = max_requests_per_minute
        self.max_concurrent = max_concurrent_tasks
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._active_tasks: dict[str, set[str]] = defaultdict(set)

    def check_rate_limit(self, user_id: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        q = self._hits[user_id]
        cutoff = now - 60.0
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= self.max_rpm:
            retry_after = max(1, int(60.0 - (now - q[0])))
            return False, retry_after
        q.append(now)
        return True, 0

    def register_task(self, user_id: str, task_id: str) -> bool:
        """Register an active task for user_id; returns False if over cap."""
        active = self._active_tasks[user_id]
        if task_id not in active and len(active) >= self.max_concurrent:
            return False
        active.add(task_id)
        return True

    def release_task(self, user_id: str, task_id: str) -> None:
        self._active_tasks[user_id].discard(task_id)

    def active_count(self, user_id: str) -> int:
        return len(self._active_tasks[user_id])

    def clear(self) -> None:
        self._hits.clear()
        self._active_tasks.clear()


_LIMITER = UserRateLimiter()


def get_user_rate_limiter() -> UserRateLimiter:
    return _LIMITER
