"""
Provider-independent tests for P0, P1, and provider-related P2 improvements:
  - Single active orchestrator per session + superseded task rejection
  - Post-action observation reuse (eliminates redundant AGENT_OBSERVE)
  - Guards (no-effect loop detection & stop)
  - CompletionDebt (blocks premature COMPLETE on unverified no-effect actions)
  - Bounded action batching (continues across fills, halts on consequential/nav/error)
  - Revision-aware DOM diffs & context elision
  - Authoritative state & missed-event restoration (/tasks/active?since_seq=...)
  - Provider max_retries=0 & reasoning_effort fallback
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient

from app.agent import orchestrator as orch_module
from app.agent.agent_state_store import get_agent_state_store
from app.agent.completion import CompletionDebt
from app.agent.dom_diff import format_observation_diff
from app.agent.guards import Guards
from app.agent.provider import GroqProvider
from app.agent.safety import validate_action_proposal
from app.agent.task_state import AgentTaskState
from app.main import app


class _StubProvider:
    provider_name = "stub"
    model_name = "stub-model"

    def __init__(self, decisions):
        self.decisions = list(decisions)
        self.calls = []

    async def generate_decision(self, **kw):
        self.calls.append(kw)
        item = self.decisions.pop(0)
        if callable(item):
            item = await item()
        return item, {"tokens_in": 50, "tokens_out": 20, "total_tokens": 70, "provider": "stub", "model": "stub-model"}


def test_single_active_orchestrator_supersedes_prior():
    async def run():
        entered = asyncio.Event()

        async def hang():
            entered.set()
            await asyncio.Event().wait()

        class Bridge:
            async def broadcast(self, ev):
                if ev["type"] == "AGENT_OBSERVE":
                    o1.on_observation_received({"observationId": "obs-1", "compact": "[1] btn", "structured": {}})

        s1 = AgentTaskState(goal="Old task", tab_id=42)
        o1 = orch_module.Orchestrator(s1, Bridge(), _StubProvider([hang]))
        o1.start()
        await asyncio.wait_for(entered.wait(), 1)

        stopped = await orch_module.cancel_active_orchestrators(tab_id=42)
        assert stopped == 1
        assert s1.superseded is True
        assert s1.cancelled is True
        assert s1.status == "cancelled"

    asyncio.run(run())


def test_post_action_observation_reused_without_double_observe(monkeypatch):
    async def run():
        monkeypatch.setattr(orch_module, "SETTLE_TIMEOUT", 0)
        events = []
        obs1 = {"observationId": "obs-1", "compact": "[1] textbox Name", "structured": {"page": {"url": "http://127.0.0.1/f"}, "elements": [{"ref": 1, "label": "Name"}]}}
        obs2 = {"observationId": "obs-2", "compact": '[1] textbox Name val="Ada"', "structured": {"page": {"url": "http://127.0.0.1/f"}, "elements": [{"ref": 1, "label": "Name", "value": "Ada"}]}}

        class Bridge:
            async def broadcast(self, ev):
                events.append(ev["type"])
                if ev["type"] == "AGENT_OBSERVE":
                    orch.on_observation_received(obs1)
                elif ev["type"] == "AGENT_EXECUTE":
                    orch.on_action_result_received({
                        "status": "verified",
                        "verification": {"verified": True, "detail": "Name=Ada"},
                        "effect": {"verdict": "changed", "signals": ["dom_mutated:1"]},
                        "observation": obs2,
                    })

        s = AgentTaskState(goal="Fill Name", tab_id=1)
        p = _StubProvider([
            {"decision": "ACT", "action": {"type": "fill", "ref": 1, "observationId": "obs-1", "params": {"value": "Ada"}}, "reason_summary": "Fill Name", "task_version": 1},
            {"decision": "COMPLETE", "reason_summary": "Done", "task_version": 1},
        ])
        orch = orch_module.Orchestrator(s, Bridge(), p)
        await asyncio.wait_for(orch.start(), 3)
        assert s.status == "completed"
        assert events.count("AGENT_OBSERVE") == 1  # reused obs2 from ACTION_RESPONSE!
        assert events.count("AGENT_EXECUTE") == 1

    asyncio.run(run())


def test_bounded_batch_executes_all_fills_in_one_llm_turn(monkeypatch):
    async def run():
        monkeypatch.setattr(orch_module, "SETTLE_TIMEOUT", 0)
        events = []
        obs_base = {"observationId": "obs-1", "compact": "[1] A\n[2] B\n[3] C", "structured": {"page": {"url": "http://127.0.0.1/f"}, "elements": [{"ref": 1, "label": "A"}, {"ref": 2, "label": "B"}, {"ref": 3, "label": "C"}]}}

        class Bridge:
            def __init__(self):
                self.n = 0

            async def broadcast(self, ev):
                events.append(ev["type"])
                if ev["type"] == "AGENT_OBSERVE":
                    orch.on_observation_received(obs_base)
                elif ev["type"] == "AGENT_EXECUTE":
                    self.n += 1
                    orch.on_action_result_received({
                        "status": "verified",
                        "verification": {"verified": True, "detail": f"field {self.n} ok"},
                        "effect": {"verdict": "changed", "signals": ["dom_mutated:1"]},
                        "observation": {**obs_base, "observationId": f"obs-{self.n + 1}"},
                    })

        batch_decision = {
            "decision": "ACT",
            "actions": [
                {"type": "fill", "ref": 1, "observationId": "obs-1", "params": {"value": "x"}},
                {"type": "fill", "ref": 2, "observationId": "obs-1", "params": {"value": "y"}},
                {"type": "fill", "ref": 3, "observationId": "obs-1", "params": {"value": "z"}},
            ],
            "reason_summary": "Fill 3 fields",
            "task_version": 1,
        }
        ok, err = validate_action_proposal(batch_decision)
        assert ok, err

        s = AgentTaskState(goal="Fill 3 fields", tab_id=2)
        p = _StubProvider([batch_decision, {"decision": "COMPLETE", "reason_summary": "All 3 filled", "task_version": 1}])
        orch = orch_module.Orchestrator(s, Bridge(), p)
        await asyncio.wait_for(orch.start(), 3)
        assert s.status == "completed"
        assert len(p.calls) == 2
        assert events.count("AGENT_EXECUTE") == 3
        assert events.count("AGENT_OBSERVE") == 1

    asyncio.run(run())


def test_guards_stop_repeated_no_effect_clicks(monkeypatch):
    async def run():
        monkeypatch.setattr(orch_module, "SETTLE_TIMEOUT", 0)
        obs = {"observationId": "obs-1", "compact": "[1] button Dead", "structured": {"page": {"url": "https://example.test"}, "elements": [{"ref": 1, "label": "Dead"}]}}

        class Bridge:
            async def broadcast(self, ev):
                if ev["type"] == "AGENT_OBSERVE":
                    orch.on_observation_received(obs)
                elif ev["type"] == "AGENT_EXECUTE":
                    orch.on_action_result_received({
                        "status": "verified",
                        "verification": {"verified": False, "note": "no change"},
                        "effect": {"verdict": "none", "signals": []},
                        "observation": obs,
                    })

        click_dead = {"decision": "ACT", "action": {"type": "click", "ref": 1, "observationId": "obs-1"}, "reason_summary": "Click Dead", "task_version": 1}
        s = AgentTaskState(goal="Click dead button", tab_id=3)
        p = _StubProvider([click_dead, click_dead, click_dead])
        orch = orch_module.Orchestrator(s, Bridge(), p)
        await asyncio.wait_for(orch.start(), 3)
        assert s.status == "failed"
        assert len(p.calls) == 3

    asyncio.run(run())


def test_completion_debt_blocks_unverified_complete():
    debt = CompletionDebt()
    debt.record({"type": "click", "ref": 1}, "verified", tab_id=1, effect_verdict="none", verified=False)
    assert debt.refusal_reason() is not None
    debt.bump_observation(tab_id=1)
    assert debt.refusal_reason() is None


def test_dom_diff_same_url_vs_new_url():
    prev = "\n".join(f"[{i}] link Item {i}" for i in range(1, 30))
    nxt = prev.replace("[5] link Item 5", "[5] link Item 5 UPDATED")
    diff_text, is_diff = format_observation_diff(prev, nxt, "obs-1", "obs-2", same_url=True)
    assert is_diff is True
    assert len(diff_text) < len(nxt)
    full_text, is_diff2 = format_observation_diff(prev, nxt, "obs-1", "obs-2", same_url=False)
    assert is_diff2 is False
    assert full_text == nxt


def test_active_task_restore_and_superseded_message_rejected():
    store = get_agent_state_store()
    s_old = AgentTaskState(goal="Old", tab_id=99)
    s_old.superseded = True
    s_old.status = "cancelled"
    store.create(s_old)

    s_new = AgentTaskState(goal="New", tab_id=99)
    s_new.status = "running"
    s_new.record_event({"type": "TASK_RUNNING", "task_id": s_new.task_id, "version": 1, "status": "running", "message": "Go"})
    s_new.record_event({"type": "TASK_PROGRESS", "task_id": s_new.task_id, "version": 1, "status": "running", "message": "Step 1"})
    store.create(s_new)

    client = TestClient(app)
    resp = client.get("/tasks/active", params={"tab_id": 99, "since_seq": 1})
    assert resp.status_code == 200
    data = resp.json()
    assert data["task"]["task_id"] == s_new.task_id
    assert [e["seq"] for e in data["events"]] == [2]

    msg_resp = client.post(f"/tasks/{s_old.task_id}/message", json={"text": "Correction"})
    assert msg_resp.status_code == 409

    store.delete(s_old.task_id)
    store.delete(s_new.task_id)


def test_groq_reasoning_effort_fallback(monkeypatch):
    async def run():
        monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
        p = GroqProvider(mock=True, model="openai/gpt-oss-120b")
        p._mock = False
        seen_kwargs = []

        async def fake_create(**kwargs):
            seen_kwargs.append(dict(kwargs))
            if "reasoning_effort" in kwargs:
                raise RuntimeError("Unsupported parameter: reasoning_effort")
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"decision":"COMPLETE","reason_summary":"ok","task_version":1}'))],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            )

        p._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create)))
        decision, _ = await p.generate_decision("Goal", "obs", {}, [], 1)
        assert decision["decision"] == "COMPLETE"
        assert "reasoning_effort" in seen_kwargs[0]
        assert "reasoning_effort" not in seen_kwargs[1]
        assert p._reasoning_dropped is True

    asyncio.run(run())
