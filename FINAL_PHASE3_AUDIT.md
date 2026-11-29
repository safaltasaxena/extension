# FINAL_PHASE3_AUDIT.md — Intelligence, Execution Efficiency & Manual Failure Audit (Revised)

**Date:** 2026-11-29 (revised)  
**Scope:** Voice Browser Agent — Phase 3 codebase investigation  
**Author:** Automated audit (Claude)  
**Constraint:** Investigation and architecture recommendations only. No production code was modified.  
**Revision note:** Deep revision addressing 8 areas: action batching architecture, FAQ discovery pipeline, information routing, answer formatting, cross-task context, security/reliability, token efficiency, and complete implementation handover.

---

## Table of Contents

1. [Section A — Confirmed Manual Failures (Root Cause Analysis)](#section-a--confirmed-manual-failures-root-cause-analysis)
2. [Section B — Action Batching Architecture](#section-b--action-batching-architecture)
3. [Section C — FAQ Discovery Pipeline (Browser-Side Trace)](#section-c--faq-discovery-pipeline-browser-side-trace)
4. [Section D — Information Routing Architecture](#section-d--information-routing-architecture)
5. [Section E — Answer Formatting Contract](#section-e--answer-formatting-contract)
6. [Section F — Verified Cross-Task Context](#section-f--verified-cross-task-context)
7. [Section G — Security & Reliability Verification](#section-g--security--reliability-verification)
8. [Section H — Token Efficiency & Latency Decomposition](#section-h--token-efficiency--latency-decomposition)
9. [Section I — Evaluation & Acceptance Criteria](#section-i--evaluation--acceptance-criteria)
10. [Section J — Complete Hydrogen Implementation Prompt](#section-j--complete-hydrogen-implementation-prompt)
11. [Section K — Remaining Uncertainties](#section-k--remaining-uncertainties)

---

## Section A — Confirmed Manual Failures (Root Cause Analysis)

### A1: Checkbox Crash — `TypeError: 'bool' object is not subscriptable`

**Symptom:** `orchestrator.py:908` crashes with `TypeError` when the agent checks/unchecks a checkbox.

**Root Cause (confirmed by code trace through extension and backend):**

The full data-flow crosses the extension–backend boundary:

1. Extension `buildVerification()` in `action-dispatch.js:195-196` for CHECK actions:
   ```js
   v.verified = el.checked === true;
   v.actual = el.checked;          // ← boolean, not string
   ```
2. Backend receives verification dict via ACTION_RESPONSE.
3. `orchestrator.py:812-818` extracts `verified_msg`:
   ```python
   verified_msg = (
       verification.get("detail") or verification.get("actual")
       if isinstance(verification, dict) else None
   )
   ```
   For CHECK/UNCHECK, `verification.detail` is `undefined` → Python `None`. Falls through `or` to `verification.actual` → **boolean `True`/`False`**.
4. `orchestrator.py:897`: `evidence = verified_msg or f"{action_type} → {action_status}"` — `True` is truthy → `evidence = True` (bool).
5. `orchestrator.py:908`: `evidence[:200]` → **TypeError: 'bool' object is not subscriptable**.

**Contrast with other action types (no crash):**
- CLICK: `v.detail` is always a string → `verified_msg` is a string → no crash.
- FILL/SELECT: `v.actual` is a string (the input's value) → no crash.
- CHECK/UNCHECK: `v.actual` is a boolean → crash.

**Fix (for Hydrogen):**

At the extraction point (`orchestrator.py:814-818`):
```python
verified_msg = verification.get("detail") if isinstance(verification, dict) else None
if verified_msg is None and isinstance(verification, dict):
    raw_actual = verification.get("actual")
    verified_msg = str(raw_actual) if raw_actual is not None else None
```

Defensive guard at the usage point (`orchestrator.py:908`):
```python
"detail": str(evidence)[:200],
```

**Blast radius:** Every `check_element` and `uncheck_element` action crashes the orchestrator loop. **P0** fix.

---

### A2: Pause/Resume Synchronization — UI Shows "Task Paused" After Resume

**Symptom:** `POST /tasks/{id}/resume` returns `{"ok": true, "status": "running"}`, but side panel UI stays on "Task paused."

**Root Cause (confirmed by code trace):**

The pause handler (`orchestrator.py:295-301`) broadcasts `TASK_PAUSED` and waits:
```python
if state.paused:
    await self._broadcast_event("TASK_PAUSED", ...)
    self._resume_event.clear()
    await self._resume_event.wait()
    continue   # ← resumes loop without broadcasting TASK_RUNNING
```

The `resume()` method (`orchestrator.py:226-232`) sets the event but does **not** broadcast:
```python
def resume(self) -> None:
    if self.state.paused:
        self.state.paused = False
        self.state.status = "running"
        self.state.log("info", "Resumed by user.")
        self._resume_event.set()
        # ← no TASK_RUNNING broadcast
```

The only `TASK_RUNNING` broadcast is at agent startup (line 277). After pause/resume the UI never receives a state change event.

**Fix:** Insert broadcast AFTER the wait returns, BEFORE the `continue`, inside the main loop's async context:
```python
await self._resume_event.wait()
await self._broadcast_event("TASK_RUNNING", "Task resumed.", "running")
continue
```

This avoids the race condition of broadcasting inside the sync `resume()` method. **P1** fix.

---

### A3: Cross-Task Context Loss

**Symptom:** Agent in Task 2 has no memory of Task 1's actions.

**Root cause confirmed:** Each SUBMIT_COMMAND creates a fresh `ToolCallingProvider` (`ws.py:234-237`) with empty `_messages` and a fresh `AgentTaskState` with empty `collected_values`, `completed_actions`, and `conversation`. This is by design — cross-task memory is a Phase 4 feature.

**Why copying `collected_values` alone is insufficient:** `collected_values` only records what was typed into fields (`orchestrator.py:869-870`). It does not record whether submit was clicked, whether submission succeeded, what the server responded with, or whether navigation occurred. See **Section F** for the verified action receipt design that addresses this properly.

**Blast radius:** Multi-step workflows spanning voice commands lose context. **P2** fix (Phase 4 feature; workaround in Section F).

---

### A4: FAQ Discovery Failure

**Symptom:** Agent fails to find FAQ sections or answer page-understanding questions.

**Root cause is multi-layered (confirmed by complete browser-side trace — see Section C for full pipeline):**

1. `find_elements` (`action-executors.js:334-355`) only searches **interactive elements** from `obs().getLastElements()` — static text and links beyond the `MAX_INTERACTIVE=400` cutoff are invisible.
2. `get_links` (`action-executors.js:357-369`) filters the same interactive set to `tag==='a' || role==='link'` — same 400-element limit.
3. `read_page` (`action-executors.js:372-392`) returns a 4000-char excerpt from 12000-char extraction — may miss footer content on long pages.
4. Compact snapshot visible text capped at 2000 chars (`observation-engine.js` `buildCompactSnapshot`).
5. `format_prioritized_observation` caps model-visible observation at 3500 chars (`provider.py:1089`).

The model has no signal that FAQ content exists, so it never calls `read_page`. It calls `done(summary="...")` with a generic answer. **P1** fix.

---

### A5: Page Understanding Quality — Generic Summaries

**Symptom:** Agent responds with "This page contains information about Python downloads" instead of structured answers.

**Root cause is threefold (confirmed):**

**(a)** System prompt (`provider.py:883-894`) is entirely action-oriented — 6 rules, all about browser actions. No guidance for information tasks.

**(b)** `done` tool's summary field (`tools.py:213`) is described as `"Brief summary"` — actively discourages detailed answers.

**(c)** The 3500-char observation prioritizes interactive elements over page content. The model literally cannot answer content questions from what it sees.

See **Sections D and E** for the information routing and answer formatting fixes. **P1** fix.

---

## Section B — Action Batching Architecture

### B.1 Current Mechanism (Confirmed)

- Groq SDK with `qwen/qwen3.8-27b` supports native parallel tool_calls.
- `provider.py:1304-1330` handles multiple tool_calls → batch actions (up to 8).
- `orchestrator.py:670-924` `_handle_act()` iterates the batch, dispatching each action sequentially to the extension.
- `safety.py:188` enforces `MAX_BATCH_ACTIONS = 8`.

### B.2 Why Batching Is Inconsistent

**Confirmed causes:**
1. **Temperature=0.1** (`provider.py:1144`) — low but non-zero, introduces variance in whether the model emits 1 or 4 tool_calls.
2. **No explicit batching instruction** in the system prompt.
3. **Observation invalidation between batch actions** — `orchestrator.py:848-856` reuses the post-action observation only if the extension returns one. DOM changes can invalidate refs.
4. **24-message sliding window** (`provider.py:897`) — individual tool calls consume context rapidly (each fill = 2 messages: assistant tool_call + tool result).

**Hypothesis (requires live testing to confirm):**
- `qwen/qwen3.8-27b` may have weaker parallel tool-call tendency than GPT-4 or Claude models at this temperature.

### B.3 Three Architecture Options Compared

| | Option 1: Prompt + Temp=0 | Option 2: Batch-Action Tool | Option 3: Execution-Plan Contract |
|---|---|---|---|
| **Mechanism** | Add batching rule to system prompt; set temperature=0 | New `batch_actions` tool accepting an array of actions | First LLM call returns plan, second executes |
| **Effort** | 10 min | 45 min | 2+ hours |
| **Risk** | Low (reversible) | Medium (new tool, new code path) | High (architecture change) |
| **LLM calls** | Same (1 per step, but model fills more per step) | Same (model uses composite tool) | +1 per task (plan step) |
| **Token cost** | No change | +~200 tokens (extra tool def) | +full context retransmission |
| **Limitation** | Soft contract — model may not comply | Model must learn new tool | Contradicts goal of fewer calls |

**Recommendation:** Option 1 for hackathon. Option 2 as Phase 4 follow-up if Option 1 proves insufficient after live testing.

### B.4 Upstream Implementation Research

**Browser Use** (MIT License, `browser-use/browser-use`)
- Action batching: `Agent.step()` in `browser_use/agent/service.py` does observe→think→act in a single step. When the LLM returns multiple tool calls, they are processed sequentially — same as our approach.
- **Key takeaway:** Browser Use also relies on prompt-guided batching, not an explicit batch tool. Their advantage is using more capable models (GPT-4, Claude) that batch more reliably.

**Nanobrowser** (Apache-2.0 License, `nanobrowser/nanobrowser`)
- Already ported to our codebase: Guards system, CompletionDebt, batch stopping policy (all adapted from `src/agents/navigator.ts` and `src/llm/limiter.ts`).
- Action batching: Uses a multi-agent pattern — navigator proposes actions, validator confirms. Batching comes from the navigator proposing multiple steps at once.
- **Key takeaway:** Multi-agent approach naturally produces batched plans but adds latency and cost from the second agent call. Not suitable for our single-agent, low-quota (7000 ITPM) constraint.

**Stagehand** (MIT License, `browserbase/stagehand`)
- Action abstraction: `lib/handlers/actHandler.ts` uses a higher-level `act()` method that takes natural language instruction + page context, decomposes internally into browser primitives, executes all.
- **Key takeaway:** Closest to Option 2 (batch tool). Their `act()` is essentially a composite action tool. They use Playwright directly (not a browser extension), so the execution layer differs. The architectural pattern (single LLM call → multiple actions) is the transferable insight.

**All three** rely on the LLM to produce batched actions — none has a deterministic "always batch" mechanism. The difference is model capability and prompt design.

---

## Section C — FAQ Discovery Pipeline (Complete Browser-Side Trace)

### C.1 Full Pipeline: Extension → Backend → Model

**Step 1 — DOM Extraction** (`observation-engine.js`):
- `extractSnapshot()` builds `{ observationId, compact, structured }`.
- `collectInteractiveElements(400)` — only elements matching 26 `INTERACTIVE_SELECTORS` (buttons, links, inputs, selects, etc.), capped at `MAX_INTERACTIVE=400`.
- `collectHeadings()` — up to 30 `h1`–`h6` elements.
- `collectVisibleText(5000)` — TreeWalker over visible text nodes, `MAX_VISIBLE_TEXT=5000`.
- `buildCompactSnapshot()` — assembles compact text. **VISIBLE TEXT excerpt capped at `compactTextLimit || 2000` chars.**

**Step 2 — Transmission** (`content-bridge.js` → `service-worker.js` → WebSocket → backend):
- `content-bridge.js` routes OBSERVE to `observation.extractSnapshot()`.
- Result sent via WebSocket to backend.

**Step 3 — Backend Processing** (`orchestrator.py` + `provider.py` + `safety.py`):
- `redact_observation()` (`safety.py:252-300`) masks sensitive element values.
- `format_prioritized_observation()` (`provider.py`) scores elements by goal relevance, form-control presence, viewport visibility.
- `_compress_observation(observation_compact, max_chars=3500)` (`provider.py:1089`) caps at **3500 chars**.

**Step 4 — Model-Visible Context** (per LLM call):
- System prompt: ~220 tokens (6 rules).
- Tool definitions: ~400-700 tokens (6-10 tools via `select_tools_for_context`).
- `PAGE_OBSERVATION` block: ≤3500 chars ≈ ≤875 tokens.
- Prior conversation messages (up to 24 in sliding window).

**Step 5 — Discovery Tools** (what the model can call):

| Tool | Source | Searches | Limit | Returns |
|---|---|---|---|---|
| `find_elements(query)` | `action-executors.js:334-355` | `obs().getLastElements()` — interactive only | 25 matches | ref, label, tag, role |
| `get_links(query)` | `action-executors.js:357-369` | Same interactive set, filtered to `tag==='a' \|\| role==='link'` | 30 matches | ref, label, href |
| `read_page(query)` | `action-executors.js:372-392` | `obs().collectVisibleText(12000)` or `document.body.innerText` | 4000 chars | Text excerpt, centered on query match |

**`read_page` is the ONLY tool that reads beyond interactive elements.**

### C.2 Why a Visible Footer Link Was Reported Nonexistent

**Confirmed root cause chain:**

1. Page has many interactive elements (navigation, download buttons, version links, table rows) → footer links may fall beyond `MAX_INTERACTIVE=400` → never enter `getLastElements()`.
2. `find_elements("FAQ")` searches only the interactive element set → footer FAQ link not found.
3. `get_links("FAQ")` same source → footer FAQ link not found.
4. Compact observation VISIBLE TEXT capped at 2000 chars → footer text unlikely to appear.
5. Model has no signal that FAQ content exists → does not call `read_page`.
6. Model calls `done(summary="...")` with generic answer from truncated observation.

**Confirmed vs Hypothesized:**

| Finding | Status | Evidence |
|---|---|---|
| `find_elements` / `get_links` search only interactive elements | **Confirmed** | `action-executors.js:334-369` — both use `obs().getLastElements()` |
| Compact visible text capped at 2000 chars | **Confirmed** | `observation-engine.js` `buildCompactSnapshot` — `compactTextLimit \|\| 2000` |
| `read_page` reads up to 12000 chars, returns 4000 | **Confirmed** | `action-executors.js:372-392` |
| `format_prioritized_observation` caps at 3500 | **Confirmed** | `provider.py:1089` |
| python.org/downloads/ has >400 interactive elements | **Hypothesis** | Plausible given navigation + download links + tables, but not measured |
| Query tokenizer may miss differently-labeled FAQ links | **Hypothesis** | `executeFindElements` uses token matching — "FAQ" may not match "Frequently Asked Questions" |

### C.3 Proposed Fixes

1. **Expand `find_elements` to search headings and visible text** (extension-side, `action-executors.js:334-355`) — after searching interactive elements, also search headings and do a text match against `collectVisibleText(12000)`.
2. **For information goals, auto-inject `read_page` result** into the first observation (see Section D).
3. **Raise compact visible text limit** from 2000 to 3000 chars — costs ~250 extra tokens but gives the model more signal about page content.

---

## Section D — Information Routing Architecture

### D.1 Why Regex Classification Is Insufficient

The original audit proposed `_INFO_RE` regex. This fails on mixed and ambiguous commands:
- "Find the FAQ section and click it" → action, but regex matches "find" + "FAQ"
- "What happens if I click submit?" → information about action
- "Read the privacy policy and tell me about data retention" → mixed navigate + read
- "Show me the submit button" → action, but regex matches "show me"

A binary regex cannot reliably separate these.

### D.2 Proposed Solution: Keyword-Weighted Scoring (No Extra LLM Call)

Replace binary regex with weighted scoring that defaults to action on ambiguity:

```python
# ws.py — intent scoring (zero additional LLM calls)

_ACTION_SIGNALS = {
    "click": 3, "tap": 3, "press": 3, "submit": 3, "fill": 3,
    "type": 3, "select": 2, "check": 2, "uncheck": 2, "toggle": 2,
    "scroll": 2, "navigate": 2, "go to": 2, "open": 2, "visit": 2,
    "download": 2, "upload": 2, "sign in": 2, "log in": 2,
    "enter": 1, "find": 1,
}

_INFO_SIGNALS = {
    "what is": 3, "what are": 3, "how do": 3, "how does": 3,
    "where is": 3, "where can": 3, "tell me": 3, "explain": 3,
    "summarize": 3, "describe": 3, "read": 2, "show me": 1,
    "list": 2, "which": 2, "who": 2, "when": 2, "why": 2,
    "latest": 2, "version": 1, "FAQ": 2,
}

_PREV_TASK_SIGNALS = {
    "did you": 3, "have you": 3, "was it": 2, "what did": 3,
    "result of": 2, "previous": 2, "last task": 3, "earlier": 2,
    "already": 2,
}

def score_intent(command: str) -> str:
    """Returns 'conversational', 'information', 'previous_task', or 'action'."""
    if _is_conversational_only(command):
        return "conversational"
    cmd_lower = command.lower()
    action_score = sum(w for p, w in _ACTION_SIGNALS.items() if p in cmd_lower)
    info_score = sum(w for p, w in _INFO_SIGNALS.items() if p in cmd_lower)
    prev_score = sum(w for p, w in _PREV_TASK_SIGNALS.items() if p in cmd_lower)
    scores = {"action": action_score, "information": info_score, "previous_task": prev_score}
    winner = max(scores, key=scores.get)
    # Default to action if ambiguous (tied or winner leads by <2)
    if scores[winner] == 0 or (winner != "action" and scores[winner] - action_score < 2):
        return "action"
    return winner
```

### D.3 How Each Route Behaves

| Route | Trigger | Behavior | LLM Calls |
|---|---|---|---|
| **Action** (default) | `score_intent → "action"` or ambiguous | Current observe → reason → act → verify loop. No change. | 2-6 |
| **Information** | `score_intent → "information"` | Same action loop, BUT first observation includes hint: "This is an information question. Use read_page(query=topic) before answering." Observation visible text raised to 4000 chars. | 1-2 |
| **Previous-task** | `score_intent → "previous_task"` | Load session receipts (Section F), inject summary into context. Single LLM call → answer. | 1 |
| **Conversational** | `_is_conversational_only()` | Existing fast path (`ws.py:168-196`). No browser observation. | 1 |

### D.4 Fallback Safety

If information route fails (model calls a browser action instead of `done`), it falls back naturally — the action loop handles it. The scoring is a **routing hint**, not a hard gate. No command is blocked from browser interaction.

---

## Section E — Answer Formatting Contract

### E.1 Problem

Currently, `done(summary="...")` is a free-text string broadcast as `TASK_COMPLETED`. The frontend renders it as-is. For information tasks, this produces unstructured, often single-sentence responses.

### E.2 Structured Response Contract (No Additional LLM Call)

**Tool schema change** (`tools.py` `done` tool):
```python
{
    "name": "done",
    "description": "Finish task. For actions: confirm what was done. "
                   "For information: provide a detailed structured answer.",
    "parameters": {
        "type": "object",
        "properties": {
            "outcome": {
                "type": "string",
                "enum": ["success", "failure", "partial"],
            },
            "summary": {
                "type": "string",
                "description": "Detailed answer or task completion summary. "
                               "Use markdown: headings, lists, tables for structure."
            },
            "answer_type": {
                "type": "string",
                "enum": ["action_confirmation", "direct_answer",
                         "summary", "list", "error"],
                "description": "Type of response.",
            },
        },
        "required": ["outcome", "summary"],
    },
}
```

### E.3 Backend Changes

**`provider.py` — `_tool_call_to_decision()`** (lines 1363-1411): Extract `answer_type` from `done()` arguments, include in COMPLETE decision.

**`orchestrator.py` — `_complete()`** (line 988): Add `answer_type` to `TASK_COMPLETED` payload:
```python
payload={
    "evidence": evidence_list,
    "answer_type": decision.get("answer_type", "action_confirmation"),
}
```

### E.4 WebSocket Event & Frontend Rendering

The side panel receives `TASK_COMPLETED` via WebSocket (`service-worker.js:258-259` → `broadcastToSidePanel`). Frontend rendering by `answer_type`:

| `answer_type` | Rendering |
|---|---|
| `action_confirmation` | Brief status line with checkmark |
| `direct_answer` | Styled markdown block with specific data |
| `summary` / `list` | Markdown with headings, lists, tables |
| `error` | Error-styled block |

The React side panel source is in `sidepanel/src/` (Vite + React, built assets in `sidepanel/assets/`).

### E.5 Constraint Compliance

No additional formatter LLM call. The model already generates summary text — the schema contract structures its output, and the frontend renders it. The model does the formatting work as part of its existing `done()` call.

---

## Section F — Verified Cross-Task Context

### F.1 Why Copying `collected_values` Is Insufficient

The original audit's A3 workaround (copy `collected_values` from prior task) only records what was typed into fields (`orchestrator.py:869-870`):
```python
if action_type in ("fill", "select") and action_status in ("verified", "executed"):
    state.collected_values[element_label] = action.get("params", {}).get("value")
```

This does NOT record: whether submit was clicked, whether submission succeeded, what the server responded with, or whether navigation occurred after submission. Telling the next task "you typed 'John' into 'First Name'" does not establish that a form was submitted.

### F.2 Verified Action Receipts Design

```python
# session_receipts.py (new file)
from dataclasses import dataclass, field
from typing import Any
import json, time

@dataclass
class ActionReceipt:
    task_id: str
    action_type: str
    target_url: str | None
    element_label: str | None
    params: dict[str, Any]       # redacted — no raw passwords
    outcome: str                  # "verified" | "executed" | "failed" | "stale"
    effect: str                   # "changed" | "none" | "unknown"
    timestamp: float

@dataclass
class TaskReceipt:
    task_id: str
    goal: str
    outcome: str                  # "success" | "failure" | "partial" | "cancelled"
    actions: list[ActionReceipt]
    collected_values: dict[str, Any]
    final_url: str | None
    timestamp: float

class SessionReceiptStore:
    """In-memory, session-scoped store of verified task outcomes."""

    def __init__(self, max_tasks: int = 20):
        self._tasks: list[TaskReceipt] = []
        self._max_tasks = max_tasks

    def record_task(self, receipt: TaskReceipt) -> None:
        self._tasks.append(receipt)
        if len(self._tasks) > self._max_tasks:
            self._tasks = self._tasks[-self._max_tasks:]

    def get_context_summary(self, max_chars: int = 1000) -> str:
        if not self._tasks:
            return ""
        lines = []
        for t in self._tasks[-5:]:
            actions_summary = ", ".join(
                f"{a.action_type}({a.element_label or ''})" for a in t.actions[-6:]
            )
            lines.append(
                f"Task '{t.goal[:80]}': {t.outcome}. "
                f"Actions: {actions_summary}. "
                f"Values: {json.dumps(t.collected_values)[:200]}"
            )
        return "\n".join(lines)[:max_chars]
```

### F.3 Integration Points

1. **Recording:** At `orchestrator._complete()` (line 988) and `stop()` (line 210), build a `TaskReceipt` from `state.completed_actions`, `collected_values`, and `verification_evidence`. Call `session_store.record_task(receipt)`.
2. **Injection:** In `ws.py`, when creating a new task (line 234), if `session_store.get_context_summary()` is non-empty, inject into the new task's `WorkingMemory.discovered_facts`.
3. **Privacy:** Store is in-memory only, scoped to the WebSocket session. On disconnect, garbage collected. Params must go through `sanitize_for_log()` (`safety.py:161-181`) before recording — never store raw passwords or tokens.

### F.4 Phase 4 Supabase Compatibility

`TaskReceipt` and `ActionReceipt` are JSON-serializable dataclasses. When Phase 4 adds Supabase:
- `SessionReceiptStore` becomes Supabase-backed.
- `TaskReceipt` → `task_receipts` table; `ActionReceipt` → `action_receipts` table with FK.
- Add `user_id` column, enforce Row-Level Security (RLS).
- In-memory interface (`record_task`, `get_context_summary`) stays the same.

---

## Section G — Security & Reliability Verification

### G.1 Action-Parameter Approval Binding

**Traced through `orchestrator.py:703-767`:**

1. Approval signature: `f"{action_type}:{ref}:{page_url or ''}"` (line 704) — binds to action type, element ref, page URL.
2. `is_consequential()` (`safety.py:76-122`) independently evaluates the action from element metadata and URL — NOT from the model's self-description.
3. `state.request_approval()` (`task_state.py:306-323`) stores `PendingApproval` with exact `action` dict, `target` URL, `observation_id`, and `task_version`.
4. On resolution (`orchestrator.py:750-756`), **ALL** must match:
   ```python
   not approval.approved
   or state.version != approval.task_version
   or approval.action != action
   or approval.target != (page_url or "")
   or approval.observation_id != obs_id
   ```

**Verdict: SECURE.** Approval is bound to exact action + target + observation + version. Stale approvals (after navigation, correction, or DOM change) are rejected. The model cannot bypass approval by changing parameters after grant. Do not weaken this mechanism.

### G.2 Type-Safety Through Verification Pipeline

**Confirmed type-safety gap in the CHECK/UNCHECK path:**

| Action Type | `v.detail` | `v.actual` | `verified_msg` type | Crashes? |
|---|---|---|---|---|
| CLICK | string | — | string | No |
| FILL | — | string | string | No |
| SELECT | — | string | string | No |
| **CHECK** | **undefined** | **boolean** | **boolean** | **Yes** |
| **UNCHECK** | **undefined** | **boolean** | **boolean** | **Yes** |

The `or` chain at `orchestrator.py:814-816` does not distinguish string from bool:
```python
verification.get("detail") or verification.get("actual")
```
When `detail` is `None`, this falls through to `actual`, which is a boolean for CHECK/UNCHECK.

**Fix must handle at extraction point AND usage point** (see A1 fix above).

### G.3 Batch Interruption Safety

**Traced through `orchestrator.py:679-681`:**

Each action in a batch checks `state.cancelled or state.paused or state.version != dispatch_version` BEFORE dispatch. After dispatch (`orchestrator.py:807-841`), in-flight actions are reconciled — guards and debt are updated before returning `None`.

**Verdict: SAFE.** Mid-batch pause/cancel/correction stops further dispatch and reconciles the in-flight action. No inconsistent state.

### G.4 Stale Element References

- `resolveTarget()` (`action-executors.js:296-303`) looks up elements by ref ID in the current observation's element map. If removed → returns null → action fails "stale."
- `orchestrator.py:872-878` handles stale: clears cached observation, forces reobserve.
- **Within a batch**, refs from the original observation are used for all actions. If action 1 triggers a re-render, later refs may be stale. The batch stopping policy (`orchestrator.py:912-920`) mitigates by halting on navigation/no-effect clicks.

**Gap:** In-page re-renders from fill/select actions could invalidate refs. This is an inherent batch limitation, partially mitigated by the staleness check in the extension.

### G.5 Resume Event Ordering

**Race condition analysis:**
1. Main loop clears `_resume_event` at line 297, then waits.
2. `resume()` checks `state.paused` (must be True) then sets the event.
3. If `resume()` is called before `_resume_event.clear()`, the set→clear→wait sequence would deadlock.

**Actual safety:** The main loop only reaches the wait after broadcasting `TASK_PAUSED`. The REST endpoint calls `resume()` in response to a user action, which happens after the UI shows "paused." The race window is effectively zero in practice, but the fix (broadcast after wait returns, not inside `resume()`) eliminates it entirely.

### G.6 Rate-Wait Synchronization

**Traced through `provider.py:76-155` (`_ProviderRateGate`):**

- Per-provider semaphore: max 2 concurrent requests (line 92-95).
- Cooldown timer from Retry-After headers (line 102-105).
- Sliding 60s ITPM budget with atomic reservation under `asyncio.Lock` (line 118-141).
- Wait is done OUTSIDE the lock (`await asyncio.sleep(wait_s)` at line 142) — prevents lock starvation.
- `commit()` replaces estimated tokens with actual provider-reported usage.

**Lazy lock creation** (`_get_lock()` line 87-89) is technically not thread-safe, but asyncio coroutines don't preempt at the `if self._lock is None` check. Safe for single-event-loop usage (our case — FastAPI runs one event loop).

**Verdict: SAFE** for production use.

### G.7 Tool-Call ID Pairing

**Traced through `provider.py:1304-1330`:**

Groq returns tool_calls with IDs. The provider records the assistant message with all tool_calls, then `record_tool_result()` is called once per tool_call with matching ID after the orchestrator processes each action individually (`orchestrator.py:901-911`). Results are queued via `_tool_result_queue` and flushed in original tool_call order.

**Verdict: CORRECT.** Each tool_call gets exactly one tool result message. Pairing is maintained.

---

## Section H — Token Efficiency & Latency Decomposition

### H.1 Measured vs Estimated — Honest Accounting

**Structurally measured (from code, not production):**
- Tool subsetting: 15 tools → 6-10 tools saves ~300-700 tokens per call (tool JSON sizes compared).
- System prompt compaction: ~988 → ~286 tokens (character count).
- Observation diff (`format_observation_diff`): IS wired in production (`provider.py:1107`), saves variable amount per same-page call.

**Estimated (NOT measured in production):**
- 12-22% overall reduction was calculated from structural savings, not before/after production measurement.
- Observation diff savings (~500-2000 tokens) estimated from diff sizes.

**These estimates must NOT be presented as measured results.**

### H.2 Architecture-Level Token Reduction

The 50% target requires **reducing LLM call count**, not just per-message compression. Each eliminated call saves the ENTIRE input context (system + tools + history + observation).

| Strategy | Mechanism | Token Saving | Confidence |
|---|---|---|---|
| **Batching** (4 calls → 2 for forms) | Prompt rule + temp=0 (Section B) | ~50% for form tasks | Medium (model-dependent) |
| **Info routing** (3-5 calls → 1-2) | Keyword scoring + read_page hint (Section D) | ~60% for info tasks | High (architecture) |
| **Minimal tool set for info tasks** | Load only 4 tools for information route | ~200-400 tokens/call | High |
| **Aggressive history compression** | Truncate old tool results to 120 chars (from 220) | ~100-300 tokens/call | High |
| **Single-turn info tasks** | Skip multi-turn loop for pure info queries | Eliminates subsequent turns | High |
| **Combined** | All above | **Target: 40-60% overall** | **Medium-High** |

**Honest assessment:** 50% is achievable for form-fill and information tasks through call-count reduction. For complex multi-step navigation (inherently sequential), savings will be smaller (10-20%). Overall reduction depends on task mix.

### H.3 Latency Decomposition

| Component | Source | Duration | Controllable? |
|---|---|---|---|
| DOM extraction | `observation-engine.js` TreeWalker | 20-100ms | Partially |
| WebSocket round-trip | service-worker.js ↔ backend | 5-20ms (localhost) | No |
| Observation processing | redact + prioritize + compress | 5-15ms | Partially |
| **Rate gate wait** | `_ProviderRateGate.reserve()` | **0-15,000ms** | **Reduce by fewer calls** |
| **Model inference** | Groq API call | **500-3,000ms** | No (provider) |
| Action dispatch | backend → extension via WS | 5-20ms | No |
| Action execution | Extension DOM interaction | 50-200ms | Partially |
| DOM settle wait | `waitForDOMSettled` (1500ms cap) | 150-1,500ms | Yes (tune quiet window) |
| Verification | `buildVerification` | 5-20ms | No |

**Key insight:** Rate gate wait and model inference are the two dominant costs. They are fundamentally different:
- **Rate gate wait** is eliminated by reducing call count (fewer calls = less ITPM consumed). With 7000 ITPM and ~2000 tokens/request, we get ~3-4 requests/minute before waiting.
- **Model inference** is fixed per call (~0.5-3s depending on Groq load).

Reducing call count addresses BOTH: fewer API calls = less quota consumed = less rate-gate waiting.

---

## Section I — Evaluation & Acceptance Criteria

### I.1 Benchmark Suite

| # | Test Case | Current | Target | Metric |
|---|---|---|---|---|
| I1 | 4-field form fill | 4-6 LLM calls | ≤2 calls | `state.request_count` |
| I2 | Checkbox toggle | Crashes (TypeError) | Succeeds | No exception |
| I3 | Pause → Resume | UI shows "paused" | UI shows "running" | TASK_RUNNING broadcast |
| I4 | "Summarize this page" | Generic 1-sentence | Structured paragraph | Manual quality |
| I5 | FAQ question | Generic answer | Specific data | Manual quality |
| I6 | Sequential tasks same tab | No cross-task context | Prior task acknowledged | Receipt store |
| I7 | Form + submit approval | Approval binds correctly | Same | Version match |
| I8 | 3-field form batch | 3 API calls | 1 batch call | `request_count` |
| I9 | "What did you just do?" | "I don't know" | Prior task summary | Receipt retrieval |
| I10 | Rate limit recovery | Waits correctly | Same | `_ProviderRateGate` logs |

### I.2 Acceptance Criteria

**P0 (must-fix before demo — Nov 30 23:59 IST):**
- I2 passes (checkbox no longer crashes)
- I3 passes (resume updates UI)
- I1 achieves ≤3 LLM calls for a 4-field form

**P1 (should-fix for quality):**
- I4 and I5 produce multi-sentence answers with specific data
- I8 demonstrates batch filling
- `done` tool description changed

**P2 (should-have for completeness):**
- I6 cross-task receipts stored
- I9 previous-task queries answered
- Answer formatting renders markdown

### I.3 How to Measure (Without Live API Calls)

1. **Crash absence:** Unit test with mock verification `{"verified": True, "actual": True}` → verify no TypeError.
2. **UI state:** Check WebSocket broadcast log for `TASK_RUNNING` after resume.
3. **LLM call count:** `state.request_count` after task completion.
4. **Batch detection:** Provider log for "parallel tool_calls: N actions."
5. **Answer quality:** Manual review of `done(summary=...)` with mock provider.
6. **Receipt store:** Assert `SessionReceiptStore._tasks` non-empty after task.
7. **Approval binding:** Unit test: modify action params after approval → verify rejection at line 750-756.

---

## Section J — Complete Hydrogen Implementation Prompt

```
You are Hydrogen, the implementation agent for Voice Browser Agent Phase 3.

CONTEXT:
- Read FINAL_PHASE3_AUDIT.md for the complete investigation.
- Hackathon deadline: November 30, 2026, 11:59 PM IST.
- Working directory: voice-browser-agent/

HARD CONSTRAINTS:
- Do NOT add new pip dependencies.
- Do NOT change the approval security mechanism (Section G.1 confirms it is correct).
- Do NOT hardcode URLs, page selectors, or website-specific workflows.
- Do NOT add mandatory separate LLM calls for classification or formatting.
- Do NOT remove rate limits or bypass provider restrictions.
- Do NOT break tool-call ID pairing (Section G.7 confirms it is correct).
- Do NOT present estimated savings as measured results.
- Keep the system prompt under 400 tokens after all changes.
- Conserve API credits — use mock providers for testing where possible.

═══════════════════════════════════════════════════════════════════
P0 — CRITICAL FIXES (must complete before demo)
═══════════════════════════════════════════════════════════════════

1. FIX A1 — Checkbox TypeError (5 min)
   File: backend/app/agent/orchestrator.py

   Line 814-818 — fix verification extraction to handle bool:
     BEFORE:
       verified_msg = (
           verification.get("detail") or verification.get("actual")
           if isinstance(verification, dict)
           else None
       )
     AFTER:
       verified_msg = verification.get("detail") if isinstance(verification, dict) else None
       if verified_msg is None and isinstance(verification, dict):
           raw_actual = verification.get("actual")
           verified_msg = str(raw_actual) if raw_actual is not None else None

   Line 908 — defensive str() coercion:
     BEFORE: "detail": evidence[:200],
     AFTER:  "detail": str(evidence)[:200],

   REGRESSION TEST:
     - Mock verification = {"verified": True, "actual": True} → no TypeError
     - Mock verification = {"verified": True, "detail": "checkbox checked"} → evidence == "checkbox checked"
     - Mock verification = {"verified": True, "actual": "string value"} → evidence == "string value"

2. FIX A2 — Resume TASK_RUNNING broadcast (10 min)
   File: backend/app/agent/orchestrator.py

   After line 300 (after await self._resume_event.wait()),
   BEFORE the continue at line 301, add:
     await self._broadcast_event("TASK_RUNNING", "Task resumed.", "running")

   Do NOT put the broadcast inside resume() — it is a sync method
   called from the REST endpoint (agent_routes.py:165-184).

   REGRESSION TEST:
     - Mock orchestrator with paused state → call resume() →
       assert TASK_RUNNING broadcast after _resume_event.wait() returns

3. ADD batching system prompt rule + temperature fix (10 min)
   File: backend/app/agent/provider.py

   In _build_tool_system_prompt() (lines 883-894), add after rule 4:
     "5. For multi-field forms, emit ALL type_text/select_option calls
      as parallel tool_calls in ONE response."
   Renumber rules 5→6, 6→7.

   In _dispatch_completion() line 1144:
     Change temperature=0.1 to temperature=0.0

   VERIFY: System prompt stays under 400 tokens.

4. ADD information task system prompt rule (5 min)
   File: backend/app/agent/provider.py

   In _build_tool_system_prompt(), add rule:
     "N. For information goals (summarize, explain, what/how/where),
      call read_page(query=topic) FIRST, then provide a detailed
      answer in done(summary=...) with specific data."

5. FIX done tool description (2 min)
   File: backend/app/agent/tools.py
   Line 213:
     BEFORE: "description": "Brief summary"
     AFTER:  "description": "Detailed answer or task completion summary.
              Use specific data, not generic descriptions."

═══════════════════════════════════════════════════════════════════
P1 — QUALITY IMPROVEMENTS (implement if time permits)
═══════════════════════════════════════════════════════════════════

6. ADD intent scoring (30 min)
   File: backend/app/api/ws.py

   Add score_intent() function (Section D.2 for full implementation).
   At command routing (lines 163-196), use score_intent():
   - "conversational" → existing fast path
   - "information" → action path with auto-injected read_page hint
   - "previous_task" → requires item 8
   - "action" → no change

7. ADD answer_type to done tool (15 min)
   File: backend/app/agent/tools.py — add answer_type enum (Section E.2)
   File: backend/app/agent/orchestrator.py — include in TASK_COMPLETED payload
   File: backend/app/agent/provider.py — extract in _tool_call_to_decision()

8. ADD session receipt store (45 min)
   New file: backend/app/agent/session_receipts.py (Section F.2)
   File: backend/app/api/ws.py — create per-session store
   File: backend/app/agent/orchestrator.py — record at _complete() and stop()
   PRIVACY: Redact params via sanitize_for_log() before storing.

═══════════════════════════════════════════════════════════════════
P2 — ARCHITECTURE ENHANCEMENTS (Phase 4 candidates)
═══════════════════════════════════════════════════════════════════

9. EXPAND find_elements to search headings + visible text (45 min)
   File: extension/content/action-executors.js (lines 334-355)

10. RAISE compact visible text limit (5 min)
    File: extension/content/observation-engine.js — 2000 → 3000
    File: backend/app/agent/provider.py — consider 3500 → 4000 for info tasks

11. ADD batch_actions composite tool (Phase 4, only if Option 1 insufficient)
    See Section B.3 Option 2 for design.

═══════════════════════════════════════════════════════════════════
E2E TEST PLAN
═══════════════════════════════════════════════════════════════════

Use LOCAL HTML test pages (not external sites) to conserve credits:

E1: Local form with 4 fields + checkbox.
  - Fill all fields → verify ≤3 LLM calls
  - Check/uncheck → verify no TypeError

E2: Pause during form fill → Resume.
  - Verify TASK_RUNNING broadcast in WebSocket log

E3: Local page with FAQ-style content.
  - Ask "What is the main topic?" → verify specific answer
  - Verify read_page was called (tool call log)

E4: Two sequential tasks on same tab.
  - Task 1: Fill form. Task 2: "What did you just fill in?"
  - Verify Task 2 context includes prior actions (requires P1 item 8)

E5: Approval flow on local form.
  - Trigger submit → verify approval popup → approve → verify execution
  - Trigger submit → reject → verify agent replans

CONTROLLED LIVE BENCHMARK (optional, uses credits):
  - Run E1 and E3 against Groq with real model
  - Record: LLM call count, total tokens, wall-clock time
  - Compare against pre-change baseline if available
  - Report as "measured" ONLY if actually run
```

---

## Section K — Remaining Uncertainties

1. **Model batching compliance.** Whether `qwen/qwen3.8-27b` reliably emits parallel tool_calls with the new prompt + temperature=0 can only be validated with live testing. The prompt change is necessary but may not be sufficient.

2. **Intent scoring accuracy.** Keyword-weighted scoring (Section D.2) will misclassify some commands. Known edge cases: "find the download button and click it" (action with info-sounding "find"), "read the terms and accept them" (mixed). Needs testing on 20+ real commands.

3. **Resume broadcast timing.** The recommended fix (broadcast after `_resume_event.wait()` returns) has a theoretical ~50ms window where UI still shows "paused" (one loop iteration). Acceptable.

4. **Cross-task receipt store memory.** Capped at 20 tasks. Older receipts are dropped. Intentional — the store is for recent context, not an audit trail.

5. **`find_elements` interactive-only limitation.** Expanding to search headings + visible text (P2 item 9) requires extension-side changes. Current behavior is by design (interactive elements are what the agent can ACT on), but information tasks need broader visibility.

6. **Token estimation accuracy.** `est_tokens = chars // 4 + 120` (`provider.py:1130`) is approximate for the qwen tokenizer. May differ ±20%. Affects ITPM budget pacing but not correctness.

7. **Observation diff threshold.** The 85% threshold for diff-to-full fallback has not been tuned against real page navigation patterns. Single-page apps with heavy re-renders may see no benefit.

8. **Stale refs within batch.** Refs from the original observation are used for all batch actions. If action 1 triggers a re-render, later refs may be stale. Mitigated by batch stopping policy for navigation, but not for in-page re-renders.

---

*End of audit. This document is the single deliverable for Phase 3 investigation. Hydrogen should implement fixes in priority order (Section J). All findings are distinguished as confirmed (code-traced) or hypothesized (requires live testing). No production code was modified.*
