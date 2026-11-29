"""
Native tool definitions for the browser agent.

Defines browser capabilities as Groq/OpenAI-compatible function-calling tools.
Each tool maps to an existing browser action executor in the extension.

Design notes:
  - Tool schemas are provider-agnostic (OpenAI function-calling format).
  - The orchestrator translates tool calls into extension action dispatches.
  - The done() and ask_user() tools are agent-control tools, not browser actions.
  - Tool results are structured for meaningful multi-turn reasoning.
"""
from __future__ import annotations

from typing import Any

BROWSER_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "click",
            "description": "Click a link, button, tab, or menu item.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ref": {"type": "integer", "description": "Element ref from observation"},
                },
                "required": ["ref"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": "Clear and type text into an input or editable element.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ref": {"type": "integer", "description": "Input element ref"},
                    "value": {"type": "string", "description": "Text to type"},
                },
                "required": ["ref", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "select_option",
            "description": "Select a dropdown option by text or value.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ref": {"type": "integer", "description": "Select element ref"},
                    "value": {"type": "string", "description": "Option text or value"},
                },
                "required": ["ref", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_element",
            "description": "Check a checkbox or toggle switch on.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ref": {"type": "integer", "description": "Element ref"},
                },
                "required": ["ref"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "uncheck_element",
            "description": "Uncheck a checkbox or toggle switch off.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ref": {"type": "integer", "description": "Element ref"},
                },
                "required": ["ref"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "scroll_page",
            "description": "Scroll page to reveal hidden content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "direction": {
                        "type": "string",
                        "enum": ["up", "down", "left", "right"],
                        "description": "Direction",
                    },
                    "amount": {"type": "integer", "description": "Pixels (default 500)"},
                },
                "required": ["direction"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "press_key",
            "description": "Press a keyboard key (Enter, Escape, Tab, etc.).",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "Key name"},
                },
                "required": ["key"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "navigate",
            "description": "Navigate to a URL observed on the page.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Target URL"},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "go_back",
            "description": "Go back in browser history.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_elements",
            "description": "Search all page elements by text when target is missing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search text"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_links",
            "description": "List page links optionally filtered by query.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Optional filter"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_page",
            "description": "Read visible page text or a specific section.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Optional section/topic"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_user",
            "description": "Ask user for missing personal data or clarification (never ask for refs).",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "Question for user"},
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "done",
            "description": "Finish task. For actions: confirm what was done. For info: give detailed structured answer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "outcome": {
                        "type": "string",
                        "enum": ["success", "failure", "partial"],
                        "description": "Outcome",
                    },
                    "summary": {
                        "type": "string",
                        "description": "Detailed answer or completion summary. Use markdown headings, lists, or tables for structure.",
                    },
                    "answer": {
                        "type": "string",
                        "description": "Optional user-facing formatted answer if distinct from summary.",
                    },
                    "answer_type": {
                        "type": "string",
                        "enum": [
                            "action_confirmation",
                            "direct_answer",
                            "summary",
                            "list",
                            "table",
                            "clarification",
                            "partial",
                            "error",
                        ],
                        "description": "Response format type.",
                    },
                },
                "required": ["outcome", "summary"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_approval",
            "description": "Request approval before submitting, sending, deleting, or purchasing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action_description": {"type": "string", "description": "Action summary"},
                    "target": {"type": "string", "description": "Target site or recipient"},
                    "details": {"type": "object", "description": "Values being submitted"},
                },
                "required": ["action_description", "target"],
            },
        },
    },
]

TOOL_NAME_TO_ACTION: dict[str, str] = {
    "click": "click",
    "type_text": "fill",
    "select_option": "select",
    "check_element": "check",
    "uncheck_element": "uncheck",
    "scroll_page": "scroll",
    "press_key": "press_key",
    "navigate": "navigate",
    "go_back": "go_back",
    "find_elements": "find_elements",
    "get_links": "get_links",
    "read_page": "read_page",
}

CONTROL_TOOLS = frozenset({"done", "ask_user", "request_approval", "expand_tools"})

_TOOL_BY_NAME: dict[str, dict[str, Any]] = {
    t["function"]["name"]: t for t in BROWSER_TOOLS
}

EXPAND_TOOLS_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "expand_tools",
        "description": "Unlock all browser tools (form inputs, dropdowns, checkboxes, navigate, go_back, get_links, request_approval) if a needed tool is missing.",
        "parameters": {"type": "object", "properties": {}},
    },
}

_CORE_TOOLS = ("click", "scroll_page", "find_elements", "read_page", "ask_user", "done")
_FORM_TOOLS = ("type_text", "select_option", "check_element", "uncheck_element", "press_key", "request_approval")
_NAV_TOOLS = ("get_links", "navigate", "go_back")

_FORM_OBS_MARKERS = ("textbox", "searchbox", "combobox", "checkbox", "radio", "input", "textarea", "select")
_FORM_GOAL_WORDS = ("fill", "type", "enter", "input", "select", "country", "name", "email", "form", "check", "submit", "send")
_CONSEQ_WORDS = ("submit", "send", "delete", "remove", "purchase", "buy", "pay", "checkout", "confirm", "post")
_NAV_GOAL_WORDS = ("open", "go", "back", "navigate", "visit", "link", "privacy", "reference", "read", "summarize", "summary")


def select_tools_for_context(
    observation_text: str = "",
    goal: str = "",
    expanded: bool = False,
) -> list[dict[str, Any]]:
    """
    Select a context-appropriate subset of BROWSER_TOOLS to reduce schema tokens.

    Always preserves core navigation/discovery/reading/clarification/completion
    tools plus an explicit expand_tools escape hatch. Falls back to full
    BROWSER_TOOLS when expanded=True or both form and navigation signals appear.
    """
    if expanded:
        return BROWSER_TOOLS

    obs_lower = (observation_text or "").lower()
    goal_lower = (goal or "").lower()

    has_form_obs = any(m in obs_lower for m in _FORM_OBS_MARKERS)
    has_form_goal = any(w in goal_lower for w in _FORM_GOAL_WORDS)
    has_conseq = any(w in goal_lower for w in _CONSEQ_WORDS)
    has_nav_goal = any(w in goal_lower for w in _NAV_GOAL_WORDS)

    names: list[str] = list(_CORE_TOOLS)
    if has_form_obs or has_form_goal:
        names.extend(_FORM_TOOLS)
    if not (has_form_obs and has_form_goal) or has_nav_goal:
        names.extend(_NAV_TOOLS)
    if has_conseq and "request_approval" not in names:
        names.append("request_approval")

    # Deduplicate preserving order
    seen: set[str] = set()
    selected: list[dict[str, Any]] = []
    for n in names:
        if n not in seen and n in _TOOL_BY_NAME:
            seen.add(n)
            selected.append(_TOOL_BY_NAME[n])

    # If nearly all tools are selected anyway, return full BROWSER_TOOLS cleanly
    if len(selected) >= len(BROWSER_TOOLS) - 1:
        return BROWSER_TOOLS

    selected.append(EXPAND_TOOLS_SCHEMA)
    return selected


_REF_REQUIRED_TOOLS = frozenset({
    "click", "type_text", "select_option", "check_element", "uncheck_element",
})


def tool_call_to_action(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any] | None:
    """Convert a native tool call into the action dict expected by the orchestrator/extension."""
    if not isinstance(arguments, dict):
        return None
    action_type = TOOL_NAME_TO_ACTION.get(tool_name)
    if action_type is None:
        return None

    action: dict[str, Any] = {"type": action_type}

    if tool_name in _REF_REQUIRED_TOOLS:
        raw_ref = arguments.get("ref")
        if raw_ref is None or isinstance(raw_ref, bool):
            return None
        try:
            ref_int = int(raw_ref)
        except (TypeError, ValueError):
            return None
        if ref_int < 0:
            return None
        action["ref"] = ref_int
    elif "ref" in arguments and arguments["ref"] is not None:
        if isinstance(arguments["ref"], bool):
            return None
        try:
            ref_int = int(arguments["ref"])
        except (TypeError, ValueError):
            return None
        if ref_int < 0:
            return None
        action["ref"] = ref_int

    params: dict[str, Any] = {}
    if tool_name == "type_text":
        val = arguments.get("value")
        if val is None:
            return None
        params["value"] = str(val)
    elif tool_name == "select_option":
        val = arguments.get("value")
        if val is None or not str(val).strip():
            return None
        params["value"] = str(val)
    elif tool_name == "scroll_page":
        direction = str(arguments.get("direction", "down")).lower()
        if direction not in ("up", "down", "left", "right"):
            direction = "down"
        params["direction"] = direction
        try:
            params["amount"] = max(50, min(5000, int(arguments.get("amount", 500))))
        except (TypeError, ValueError):
            params["amount"] = 500
    elif tool_name == "press_key":
        key = str(arguments.get("key", "Enter")).strip()
        if not key:
            return None
        params["key"] = key
    elif tool_name == "navigate":
        url = str(arguments.get("url", "")).strip()
        if not url:
            return None
        params["url"] = url
    elif tool_name == "find_elements":
        params["query"] = str(arguments.get("query", ""))
    elif tool_name == "get_links":
        params["query"] = str(arguments.get("query", ""))
    elif tool_name == "read_page":
        params["query"] = str(arguments.get("query", ""))

    if params:
        action["params"] = params

    return action
