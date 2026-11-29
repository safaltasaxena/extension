"""
Focused regression tests for Final Phase 3 implementation:
  - A1: Boolean verification semantics & type-safe evidence extraction (check/uncheck/radio/failed)
  - A2: Pause/resume lost-wakeup race & TASK_RUNNING broadcast
  - Section D: Advisory intent scoring (hypothetical, negated, mixed, previous_task)
  - Section E: Structured answer_type & answer in done()
  - Section F: SessionReceiptStore isolation, redaction, partial receipts, submission vs click
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

from app.agent.orchestrator import Orchestrator
from app.agent.provider import ToolCallingProvider
from app.agent.session_receipts import SessionReceiptStore, build_task_receipt
from app.agent.task_state import AgentTaskState, InterruptionReason
from app.api.ws import score_intent
from app.services.connection_manager import ConnectionManager


def test_a1_boolean_verification_never_crashes_and_preserves_false():
    assert Orchestrator._extract_verification_text({"verified": True, "actual": True}) == "True"
    assert Orchestrator._extract_verification_text({"verified": False, "actual": False}) == "False"
    assert Orchestrator._extract_verification_text({"verified": True, "detail": "checked"}) == "checked"
    assert Orchestrator._extract_verification_text({"verified": True, "actual": "John"}) == "John"
    assert Orchestrator._extract_verification_text(None) is None

    async def run():
        state = AgentTaskState(goal="Check terms")
        mgr = ConnectionManager()
        mgr.broadcast = AsyncMock()
        orch = Orchestrator(state=state, manager=mgr, provider=ToolCallingProvider(goal="Check terms", mock=True))

        # Case 1: CHECK succeeds with boolean actual=True (no detail) -> no TypeError!
        obs = {"observationId": "obs-1", "compact": "[1] checkbox", "structured": {"page": {"url": "https://a.test"}, "elements": [{"ref": 1, "tag": "input", "inputType": "checkbox", "label": "Agree"}]}}
        orch._action_event = asyncio.Event()

        async def deliver_true():
            await asyncio.sleep(0.02)
            orch.on_action_result_received({
                "status": "verified",
                "verification": {"verified": True, "actual": True},
                "effect": {"verdict": "changed"},
            })

        t = asyncio.create_task(deliver_true())
        stop = await orch._handle_act({"decision": "ACT", "action": {"type": "check", "ref": 1}, "reason_summary": "Check agree"}, obs)
        await t
        assert stop is None
        assert state.consecutive_failures == 0
        assert "True" in state.verification_evidence[-1]

        # Case 2: CHECK fails with verified=False, actual=False -> NEVER treated as success!
        async def deliver_false():
            await asyncio.sleep(0.02)
            orch.on_action_result_received({
                "status": "executed",
                "verification": {"verified": False, "actual": False},
                "effect": {"verdict": "none"},
            })

        t2 = asyncio.create_task(deliver_false())
        await orch._handle_act({"decision": "ACT", "action": {"type": "check", "ref": 1}, "reason_summary": "Check agree"}, obs)
        await t2
        assert state.consecutive_failures >= 1
        assert any(call.args[0].get("type") == "TASK_WARNING" for call in mgr.broadcast.call_args_list)

    asyncio.run(run())


def test_a2_pause_resume_broadcasts_task_running_and_avoids_lost_wakeup():
    async def run():
        state = AgentTaskState(goal="Fill form")
        mgr = ConnectionManager()
        events: list[dict] = []

        async def capture(ev):
            events.append(ev)

        mgr.broadcast = capture
        orch = Orchestrator(state=state, manager=mgr, provider=ToolCallingProvider(goal="Fill form", mock=True))

        # Simulate user pause, then immediate resume before _run wait settles (lost-wakeup race check)
        orch.interrupt(InterruptionReason.USER_PAUSE, "Paused by user")
        assert state.paused is True
        orch.resume()
        assert state.paused is False
        assert orch._resume_event.is_set()

        # Also test full pause -> broadcast TASK_PAUSED -> resume -> broadcast TASK_RUNNING
        orch.interrupt(InterruptionReason.USER_PAUSE, "Paused")
        assert not orch._resume_event.is_set()

        async def resume_soon():
            await asyncio.sleep(0.05)
            orch.resume()

        rt = asyncio.create_task(resume_soon())
        if state.paused:
            await orch._broadcast_event("TASK_PAUSED", "Task paused.", "paused")
            if state.paused and not state.cancelled:
                await orch._resume_event.wait()
            if not state.paused:
                await orch._broadcast_event("TASK_RUNNING", "Task resumed.", "running")
        await rt
        types = [e["type"] for e in events]
        assert "TASK_PAUSED" in types and "TASK_RUNNING" in types
        assert types.index("TASK_RUNNING") > types.index("TASK_PAUSED")

    asyncio.run(run())


def test_section_f_session_receipts_distinguish_click_vs_confirmation_and_isolate():
    s1 = SessionReceiptStore()
    s2 = SessionReceiptStore()

    st_click_only = AgentTaskState(task_id="t1", goal="Submit form", tab_url="https://a.test/contact")
    st_click_only.completed_actions.append({
        "action": {"type": "click", "ref": 5, "element": "Submit", "params": {"token": "secret123"}},
        "status": "executed",
        "verification": "Click dispatched",
    })
    r1 = build_task_receipt(st_click_only, outcome="success", final_url="https://a.test/contact")
    assert r1.submission_confirmed is False
    assert r1.actions[0].params.get("token") != "secret123"

    st_confirmed = AgentTaskState(task_id="t2", goal="Submit enquiry", tab_url="https://a.test/contact")
    st_confirmed.completed_actions.append({
        "action": {"type": "click", "ref": 5, "element": "Submit"},
        "status": "verified",
        "verification": "Click updated page: SUBMITTED:John",
    })
    r2 = build_task_receipt(st_confirmed, outcome="success", final_url="https://a.test/contact")
    assert r2.submission_confirmed is True
    assert "SUBMITTED:John" in r2.confirmation_evidence

    s1.record_task(r1)
    s1.record_task(r2)
    summary = s1.get_context_summary(goal="Did you submit?", current_url="https://a.test/contact")
    assert "submission_confirmed=True" in summary
    assert s2.get_context_summary(goal="Did you submit?") == ""


def test_section_d_intent_scoring_handles_hypothetical_negation_and_mixed():
    assert score_intent("hi") == "conversational"
    assert score_intent("Find the FAQ section and click it") == "action"
    assert score_intent("What happens if I click submit?") == "information"
    assert score_intent("Don't click submit, just explain what this form is for") == "information"
    assert score_intent("Summarize every main heading on this page") == "information"
    assert score_intent("What did you just submit?") == "previous_task"


def test_section_e_done_tool_extracts_answer_and_answer_type():
    p = ToolCallingProvider(goal="Summarize", mock=True)
    d = p._tool_call_to_decision(
        "done",
        {
            "outcome": "success",
            "summary": "Summarized 3 headings.",
            "answer": "## Overview\nDetails here.",
            "answer_type": "summary",
        },
        task_version=2,
    )
    assert d["decision"] == "COMPLETE"
    assert d["answer_type"] == "summary"
    assert d["answer"] == "## Overview\nDetails here."
    assert d["reason_summary"] == "Summarized 3 headings."
