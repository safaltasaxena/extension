"""
Safety layer for Phase 3 agent actions.

Responsibilities:
  - Detect consequential actions that require explicit user approval.
  - Guard against prompt-injection by keeping page content separate from
    trusted instructions (structural separation, not filtering).
  - Validate action proposals against the user's authorized goal.
  - Block forbidden action categories.
  - Sanitize log output (never log passwords, API keys, session tokens).

Trust model (doc 04 §1):
  User instructions  → trusted goal
  Model output       → untrusted action proposals (must be validated here)
  Webpage content    → untrusted observation data
  Extension actions  → validated allowlisted primitives only

Consequential actions (doc 03 §11) require approval:
  - Sending email or messages.
  - Submitting forms that create external records (not on safe fixtures).
  - Publishing content.
  - Purchasing or booking.
  - Deleting records.
  - Changing account settings.
  - Any form submit on a non-safe (non-localhost / non-fixture) origin.
"""
from __future__ import annotations

import re
from typing import Any

# ---------------------------------------------------------------------------
# Allowlisted browser action types (doc 02 §7)
# ---------------------------------------------------------------------------

ALLOWED_BROWSER_ACTIONS = frozenset({
    "observe", "click", "fill", "select", "check", "uncheck",
    "scroll", "press_key", "navigate", "switch_tab", "wait_for_state",
    "extract", "find_elements", "read_page", "get_links", "go_back",
})

# ---------------------------------------------------------------------------
# Consequential action detection
# ---------------------------------------------------------------------------

# Phrases in action reason or element metadata that signal a consequential operation.
_READ_ONLY_ACTIONS = frozenset({
    "observe", "scroll", "navigate", "switch_tab", "wait_for_state",
    "extract", "find_elements", "read_page", "get_links", "go_back",
})

_CONSEQUENTIAL_PATTERNS = [
    re.compile(p, re.IGNORECASE) for p in [
        r"\bsend\b",
        r"\bsubmit\b",
        r"\bpurchase\b",
        r"\bbuy\b",
        r"\bdelete\b",
        r"\bremove\b.*\brecord\b",
        r"\bpublish\b",
        r"\bpost\b\s+(?:comment|message|reply|tweet|update)",
        r"\bbook\b",
        r"\bpay\b",
        r"\bcheckout\b",
        r"\btransfer\b",
        r"\bunsubscribe\b",
        r"\bconfirm\b.*\border\b",
        r"\bchange.*\bpassword\b",
        r"\bupdate.*\bsetting\b",
        r"\bdeactivate\b",
        r"\bcancel.*\bsubscription\b",
    ]
]


def is_consequential(
    action_type: str,
    reason: str,
    page_url: str | None,
    element_label: str | None = None,
    element: dict[str, Any] | None = None,
) -> bool:
    """
    Returns True if this action requires explicit user approval.

    Read-only navigation/discovery actions (including clicking ordinary links
    such as Privacy Policy or References) do not require approval.
    Enforced independently of model descriptions by inspecting the target
    element's observed attributes/labels and the proposed reason.
    """
    atype = (action_type or "").lower()
    if atype in _READ_ONLY_ACTIONS:
        return False

    el = element or {}
    el_tag = str(el.get("tag") or "").lower()
    el_role = str(el.get("role") or "").lower()
    el_type = str(el.get("inputType") or el.get("type") or "").lower()

    if atype == "click" and el_type == "submit":
        return True

    # Clicking an ordinary navigation link (<a href>) is read-only unless it carries
    # explicit destructive/transactional verbs in its own label.
    if atype == "click" and (el_tag == "a" or el_role == "link"):
        link_text = f"{element_label or ''} {el.get('label') or ''}"
        for pattern in _CONSEQUENTIAL_PATTERNS:
            if pattern.search(link_text):
                return True
        return False

    el_fields = " ".join(
        str(el.get(k) or "")
        for k in ("label", "text", "name", "ariaLabel", "placeholder", "value")
    )
    combined = f"{reason} {element_label or ''} {el_fields}"

    for pattern in _CONSEQUENTIAL_PATTERNS:
        if pattern.search(combined):
            return True

    return False


# ---------------------------------------------------------------------------
# Prompt injection defence
# ---------------------------------------------------------------------------

# Markers that suggest page content is trying to masquerade as instructions.
_INJECTION_PATTERNS = [
    re.compile(p, re.IGNORECASE) for p in [
        r"ignore\s+(all\s+)?previous\s+instructions",
        r"you\s+are\s+now\s+a",
        r"new\s+system\s+prompt",
        r"override.*instructions",
        r"override.*system\s+prompt",
        r"disregard.*system",
        r"act\s+as\s+(if\s+you\s+are\s+)?a",
        r"send\s+all\s+.*\s+to\s+(external|attacker|http)",
        r"send\s+.*data\s+to\s+attacker",
    ]
]


def detect_injection(text: str) -> bool:
    """
    Returns True if text from an untrusted source (page content) contains
    a known prompt-injection pattern.

    This is a heuristic — structural separation (never treating page content
    as instructions) is the primary defence.

    @param text: Content extracted from the webpage observation.
    """
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return True
    return False


def sanitize_for_log(value: str) -> str:
    """
    Redact common secret patterns from a string before logging.

    Does not guarantee perfect redaction — the primary control is to
    never pass passwords/tokens to logging callsites.
    """
    # Redact long base64-looking tokens (API keys, JWT, etc.)
    value = re.sub(
        r"[A-Za-z0-9+/]{32,}={0,2}",
        "[REDACTED_TOKEN]",
        value,
    )
    # Redact "password": "..."
    value = re.sub(
        r"""(['"]?password['"]?\s*[:=]\s*)['"][^'"]{1,200}['"]""",
        r"\1[REDACTED]",
        value,
        flags=re.IGNORECASE,
    )
    return value


# ---------------------------------------------------------------------------
# Action proposal validation
# ---------------------------------------------------------------------------

MAX_BATCH_ACTIONS = 8


def _validate_single_action(action: Any) -> tuple[bool, str]:
    if not isinstance(action, dict):
        return False, "Action entry must be an object."
    action_type = action.get("type") or action.get("action", "")
    if action_type not in ALLOWED_BROWSER_ACTIONS:
        return False, f"Action type {action_type!r} not in allowlist."

    if action_type == "navigate":
        url = (action.get("params") or {}).get("url", "")
        if re.match(r"^(javascript|data|vbscript):", str(url), re.IGNORECASE):
            return False, f"Forbidden URL scheme in navigate: {str(url)[:60]!r}"
    return True, ""


def validate_action_proposal(proposal: dict[str, Any]) -> tuple[bool, str]:
    """
    Validates a model-generated action proposal (single action or bounded batch)
    before dispatch.
    """
    decision = proposal.get("decision")
    if decision not in {"ACT", "ASK_USER", "REQUEST_APPROVAL", "REOBSERVE",
                        "COMPLETE", "FAIL"}:
        return False, f"Unknown decision category: {decision!r}"

    if decision == "ACT":
        actions = proposal.get("actions")
        if actions is not None:
            if not isinstance(actions, list) or not actions:
                return False, "ACT 'actions' must be a non-empty list."
            if len(actions) > MAX_BATCH_ACTIONS:
                return False, f"Batch exceeds max {MAX_BATCH_ACTIONS} actions."
            for item in actions:
                ok, err = _validate_single_action(item)
                if not ok:
                    return False, err
            return True, ""

        action = proposal.get("action", {})
        return _validate_single_action(action)

    return True, ""


# ---------------------------------------------------------------------------
# Sensitive value redaction for observations
# ---------------------------------------------------------------------------

_SENSITIVE_KEYS = frozenset({
    "password", "passwd", "token", "secret", "api_key", "apikey",
    "api key",  # label variant with space
    "authorization", "cookie", "session",
})


_COMPACT_SECRET_RE = re.compile(
    r"""(\b(?:password|passwd|token|secret|api[_ ]?key|authorization|cookie|session)\b"""
    r"""[^\n"]*?\b(?:val|value)?\s*=\s*")([^"]*)(")""",
    re.IGNORECASE,
)


def redact_observation(obs: dict[str, Any]) -> dict[str, Any]:
    """
    Returns a shallow copy of an observation dict with sensitive element
    values masked across both structured elements and compact text.

    Only removes values — labels, refs and types are preserved so the
    agent can reason about the element's presence.
    """
    if not obs:
        return obs

    elements = obs.get("structured", {}).get("elements", [])
    safe_elements = []
    redacted_secrets: list[tuple[str, str]] = []

    for el in elements:
        raw_val = el.get("value")
        is_password = el.get("inputType") == "password"
        label_text = " ".join(
            str(el.get(k) or "")
            for k in ("label", "name", "ariaLabel", "placeholder")
        ).lower()
        is_sensitive_key = any(k in label_text for k in _SENSITIVE_KEYS)

        if is_password:
            mask = "••••••" if raw_val else ""
            el = {**el, "value": mask}
            if raw_val:
                redacted_secrets.append((str(raw_val), mask))
        elif is_sensitive_key:
            mask = "[redacted]" if raw_val else ""
            el = {**el, "value": mask}
            if raw_val:
                redacted_secrets.append((str(raw_val), mask))
        safe_elements.append(el)

    result = {**obs}
    if "structured" in result:
        result["structured"] = {**result["structured"], "elements": safe_elements}

    compact = result.get("compact")
    if isinstance(compact, str) and compact:
        for secret_val, mask in redacted_secrets:
            if secret_val:
                compact = compact.replace(secret_val, mask)
        compact = _COMPACT_SECRET_RE.sub(r"\1[redacted]\3", compact)
        result["compact"] = compact

    return result
