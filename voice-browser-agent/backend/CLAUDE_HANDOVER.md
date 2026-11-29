# CLAUDE_HANDOVER.md — Voice Browser Agent Intelligence Upgrade

**Author**: Claude Opus 4.6 (Anthropic)  
**Date**: 2026-11-29  
**Status**: Core implementation complete, live-tested, all 155 offline tests pass  
**Next agent**: Hydrogen (Google Antigravity)

---

## 1. What Was Done

### Architecture Change: Single-Turn JSON → Multi-Turn Native Tool Calling

The agent's intelligence layer was upgraded from raw JSON text generation to native provider tool calling while preserving the entire browser infrastructure (extension, content scripts, service worker, React side panel, WebSocket bridge).

**Before**: The LLM received a single prompt containing the goal + observation + context, and was asked to return a JSON object like `{"decision": "ACT", "action": {"type": "click", "ref": 5}}`. This was fragile (JSON parsing failures), single-turn (no memory between steps), and used a model (`openai/gpt-oss-120b`) that did not support tool calling.

**After**: The LLM uses native function calling via Groq's `qwen/qwen3.8-27b` model. Browser actions are defined as OpenAI-compatible tool schemas. The model calls tools like `click({ref: 5})` or `done({outcome: "success"})`. Multi-turn conversation is maintained across steps, with tool results fed back after each action execution.

### Files Changed

| File | Change |
|------|--------|
| `app/agent/tools.py` | **NEW** — 15 tool definitions (click, type_text, select_option, check_element, uncheck_element, scroll_page, press_key, navigate, go_back, find_elements, get_links, read_page, ask_user, done, request_approval) + `tool_call_to_action()` converter |
| `app/agent/provider.py` | **ADDED** `ToolCallingProvider` class (~250 lines) — multi-turn tool calling with bounded context, per-task conversation state. Also fixed false-positive quota detection (Groq billing URL in error messages). Old `GroqProvider` and `GeminiProvider` preserved for fallback/chat. |
| `app/agent/orchestrator.py` | **MODIFIED** — imports `ToolCallingProvider`, feeds tool results back after every action/ASK_USER/approval path for multi-turn continuity |
| `app/api/ws.py` | **MODIFIED** — uses `create_task_provider(goal=command)` for per-task providers instead of singleton |
| `.env` | **MODIFIED** — `GROQ_MODEL=qwen/qwen3.8-27b` (was `openai/gpt-oss-120b`) |
| `tests/test_tool_calling.py` | **NEW** — 35 tests covering tools module, decision conversion, mock mode, multi-turn conversation, fake Groq integration |

### Files NOT Changed (preserved as-is)

- `app/agent/task_state.py` — conversation format unchanged (still `{role, text, ts}`)
- `app/agent/completion.py` — CompletionDebt still works via orchestrator integration
- `app/agent/guards.py` — anti-loop guards still work (action signatures unchanged)
- `app/agent/safety.py` — `validate_action_proposal()` and `is_consequential()` still validate decisions
- All extension code (manifest, service worker, content scripts, side panel)
- All WebSocket protocol messages (AGENT_OBSERVE, AGENT_EXECUTE, etc.)

---

## 2. Architecture Overview

```
User Voice/Text → Extension → WebSocket → ws.py
                                            │
                                   create_task_provider(goal)
                                            │
                                      ToolCallingProvider
                                      (per-task instance)
                                            │
                              ┌─────────────┴─────────────┐
                              │                           │
                         Orchestrator                Groq API
                     (observe→reason→act)      (qwen/qwen3.8-27b)
                              │                    native tool calls
                              │                           │
                     Extension Actions          Tool Results
                     (click, fill, etc.)        (fed back for
                                                multi-turn)
```

### Key Design Decisions

1. **Per-task provider instances**: Each orchestrator gets its own `ToolCallingProvider` with isolated conversation state. The old singleton `get_provider()` is used only for the conversational greeting path.

2. **Decision interface preserved**: `generate_decision()` still returns `(decision_dict, usage_dict)` with the same schema (`decision`, `action`, `reason_summary`, etc.). The orchestrator dispatch logic is unchanged.

3. **Tool results as feedback**: After every action execution (success, failure, stale, timeout), the orchestrator calls `provider.record_tool_result(json_summary)`. This is added to the conversation as a proper `{"role": "tool"}` message on the next `generate_decision()` call.

4. **Bounded context**: Message history is capped at 40 messages. When trimmed, system message is always preserved and orphaned tool messages are removed.

5. **done() integrates with CompletionDebt**: The `done(outcome="success")` tool call maps to `{"decision": "COMPLETE"}`, which the orchestrator still validates through `self._debt.refusal_reason()` before accepting.

---

## 3. What Works (Verified)

### Offline Tests: 155/155 pass
- 120 original tests (all existing behavior preserved)
- 35 new tests (tool definitions, conversion, mock mode, multi-turn, fake integration)

### Live API Tests (Groq qwen/qwen3.8-27b)

**Test 1: Navigation** — "Click the Privacy Policy link"
- Turn 1: `click(ref=4)` → correctly identified Privacy Policy link (26 tokens)
- Turn 2: `done(success, "Clicked the Privacy Policy link")` → multi-turn recognition (51 tokens)

**Test 2: Form filling** — "Fill name and email"
- Turn 1: `type_text(ref=1, value="John Doe")` → correct field identification
- Turn 2: `type_text(ref=2, value="john@example.com")` → correct second field
- Turn 3: Hit per-minute rate limit (7000 ITPM on free tier) — correctly handled via `ProviderRateLimitError`

### Not Yet Tested (Hydrogen must verify)

The following require the full extension running in Chrome and are listed as the 10 E2E test cases. I could not run these because:
1. The Chrome extension requires a live browser (not available in this CLI environment)
2. The Groq free tier has a 7000 tokens/minute limit which throttles rapid-fire tests

---

## 4. What Hydrogen Must Do

### Priority 1: Run 10 Live E2E Tests

These tests require launching the extension in Chrome, connecting to the backend via WebSocket, and executing real browser tasks:

| # | Test Case | What to Check |
|---|-----------|---------------|
| 1 | "Open the Privacy Policy page" on any site with a PP link | Model calls `click` on the right link, then `done(success)` |
| 2 | "What can you do?" (greeting) | Conversational reply, no agent loop |
| 3 | "Find the search box and type hello" | `find_elements` or `type_text` on correct element |
| 4 | "Fill in name: Jane, email: jane@test.com" on a form page | Multi-step `type_text`, correct field targeting |
| 5 | "Scroll down to the footer" | `scroll_page(down)`, then `done` when footer visible |
| 6 | "Go back to the previous page" | `go_back()` tool call |
| 7 | Interrupt mid-task with "Actually, use a different name" | Task version increments, correction applied, old actions dropped |
| 8 | Consequential action approval | `request_approval` before submit, correct approval flow |
| 9 | Pause/Resume during task | Task pauses, resumes with fresh observation |
| 10 | Cancel running task | Immediate stop, stale actions rejected |

### Priority 2: Rate Limit Mitigation

The Groq free tier limits `qwen/qwen3.8-27b` to 7000 input tokens per minute. Options:
- **Wait 12-15 seconds between agent steps** (current behavior with orchestrator retry)
- **Upgrade to Groq Dev tier** for higher limits
- **Switch to a different model on Groq** that has higher free limits (check `groq.com/docs/models`)
- **Add response caching** for repeated observations (future optimization)

### Priority 3: Remaining Intelligence Gaps

1. **Action batching**: The old system could batch up to 8 non-consequential actions. The new tool-calling system handles one tool call per turn. Consider using `tool_choice="required"` or parallel tool calls if Groq supports them.

2. **Observation diff**: The old `dom_diff.py` module's `elide_conversation_turn()` is imported but not deeply integrated. Consider using it to compress repeated observations in the message history.

3. **Conversation persistence**: `task_state.py` is designed for future Postgres migration (Phase 4). The `ToolCallingProvider._messages` list is in-memory only. If persistence is needed before Phase 4, serialize `_messages` alongside `AgentTaskState`.

4. **Gemini fallback**: The `GeminiProvider` was verified as quota-exhausted in the previous session. If Gemini becomes available, consider adding a `ToolCallingGeminiProvider` with the same interface.

---

## 5. How to Test Locally

```bash
# Start backend
cd voice-browser-agent/backend
source .venv/Scripts/activate   # or .venv/bin/activate on Linux
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Run offline tests
python -m pytest tests/ -x -q

# Quick live API test (requires GROQ_API_KEY in .env)
python -c "
import asyncio, json
from dotenv import load_dotenv; load_dotenv()
from app.agent.provider import ToolCallingProvider

async def test():
    p = ToolCallingProvider(goal='Click Privacy Policy')
    d, u = await p.generate_decision(
        goal='Click Privacy Policy',
        observation_compact='[1] link: \"Privacy Policy\"',
        task_context={}, conversation=[], task_version=1,
    )
    print(json.dumps(d, indent=2))

asyncio.run(test())
"
```

---

## 6. Configuration

```env
# .env
GROQ_API_KEY=gsk_...        # Required
GROQ_MODEL=qwen/qwen3.8-27b # Verified working model with native tool calling
LLM_PROVIDER=groq           # Only "groq" supported for tool calling
LLM_REASONING_EFFORT=low    # Ignored by ToolCallingProvider (no reasoning param)
GEMINI_API_KEY=...           # Only for GeminiProvider fallback (quota exhausted)
```

---

## 7. Known Issues

1. **Groq free tier rate limits**: 7000 input tokens/minute on `qwen/qwen3.8-27b`. Multi-step tasks may hit this. The orchestrator correctly pauses and shows a "Rate limit reached" message with retry timing.

2. **False-positive quota detection**: FIXED in this session. The word "billing" in Groq's error URL (`console.groq.com/settings/billing`) was triggering the quota exhaustion pattern, causing transient rate limits to be treated as permanent quota exhaustion. Fixed with a negative lookbehind in the regex.

3. **No action batching**: The tool-calling approach naturally handles one action per turn. If the model needs to fill 5 form fields, it takes 5 turns instead of batching. This is slower but more reliable (each field is verified before moving to the next).

4. **Model thinking tokens**: `qwen/qwen3.8-27b` may include internal reasoning in its output. The `content` field is captured but not shown to the user (only tool calls are dispatched).

---

## 8. Emergency Rollback

If the new tool-calling system fails catastrophically, revert to the old single-turn JSON system:

1. In `.env`, change `GROQ_MODEL=openai/gpt-oss-120b`
2. In `app/api/ws.py`, change `create_task_provider(goal=command)` back to `get_provider()`
3. The old `GroqProvider` class is fully preserved and will work as before

This requires NO code changes to provider.py — the old classes are still there.
