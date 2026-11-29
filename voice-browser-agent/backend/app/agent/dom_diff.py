"""
Revision-aware line-level DOM diffing and context elision.

Adapted from nanobrowser/nanobrowser (Apache-2.0) commit f24c0cb.
Original:
  - src/browser-control/core/perception/diff.ts
  - src/agent/elision.ts
Changes:
  - Ported from TypeScript to Python for backend prompt construction.
  - Formats compact diff blocks for same-URL incremental observations.

License: Apache-2.0 — Copyright (c) Nanobrowser Contributors
"""
from __future__ import annotations

import difflib

MAX_DIFF_LINES = 4000


def format_observation_diff(
    prev_compact: str | None,
    next_compact: str,
    prev_id: str | None,
    next_id: str | None,
    same_url: bool,
) -> tuple[str, bool]:
    """
    Return (rendered_observation, is_diff).

    When same_url is True and prev_compact is available, computes a compact
    line-level diff. Falls back to full next_compact whenever the diff is
    larger than next_compact or when URL/document changed.
    """
    if not same_url or not prev_compact:
        return next_compact, False

    if prev_compact == next_compact:
        return f"[obs {next_id or '?'} unchanged from {prev_id or '?'}]", True

    prev_lines = [l for l in prev_compact.splitlines() if l.strip()]
    next_lines = [l for l in next_compact.splitlines() if l.strip()]
    if len(prev_lines) > MAX_DIFF_LINES or len(next_lines) > MAX_DIFF_LINES:
        return next_compact, False

    sm = difflib.SequenceMatcher(None, prev_lines, next_lines, autojunk=False)
    diff_parts: list[str] = [f"[DOM DIFF {prev_id or '?'} -> {next_id or '?'}]"]
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            count = i2 - i1
            diff_parts.append(f"  = ({count} unchanged lines)")
        elif tag in ("replace", "delete"):
            for line in prev_lines[i1:i2]:
                diff_parts.append(f"  - {line}")
            if tag == "replace":
                for line in next_lines[j1:j2]:
                    diff_parts.append(f"  + {line}")
        elif tag == "insert":
            for line in next_lines[j1:j2]:
                diff_parts.append(f"  + {line}")

    diff_text = "\n".join(diff_parts)
    if len(diff_text) < int(len(next_compact) * 0.85):
        return diff_text, True
    return next_compact, False


def elide_conversation_turn(text: str, max_chars: int = 200) -> str:
    """Elide embedded page-content blocks from historical turns while keeping intent."""
    if not text:
        return ""
    if "<PAGE_OBSERVATION>" in text:
        return "[page observation elided]"
    return text[:max_chars]
