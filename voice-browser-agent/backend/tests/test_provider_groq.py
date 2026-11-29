"""
Offline async tests for GroqProvider (AsyncGroq), 429 rate-limit / quota
handling, token usage tracking, and orchestrator resumable pause on 429.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
import pytest

from app.agent import orchestrator as orch_module
from app.agent.provider import (
    GroqProvider,
    ProviderRateLimitError,
)
from app.agent.task_state import AgentTaskState


def _make_groq_response(content: str, prompt_tokens: int = 100, completion_tokens: int = 25):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


class _FakeRateLimitError(Exception):
    def __init__(self, msg: str, status_code: int = 429, retry_after: str | None = None):
        super().__init__(msg)
        self.status_code = status_code
        headers = {"retry-after": retry_after} if retry_after is not None else {}
        self.response = SimpleNamespace(headers=headers)


def test_async_groq_provider_success_and_usage():
    async def run():
        p = GroqProvider(mock=True, model="openai/gpt-oss-120b")
        p._mock = False

        calls = []

        async def fake_create(**kwargs):
            calls.append(kwargs)
            return _make_groq_response(
                '{"decision": "COMPLETE", "reason_summary": "Done", "task_version": 1}',
                prompt_tokens=150,
                completion_tokens=30,
            )

        p._client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
        )

        decision, usage = await p.generate_decision(
            goal="Test",
            observation_compact="[1] button Go",
            task_context={},
            conversation=[],
            task_version=1,
        )
        assert decision["decision"] == "COMPLETE"
        assert calls[0]["model"] == "openai/gpt-oss-120b"
        assert usage == {
            "tokens_in": 150,
            "tokens_out": 30,
            "total_tokens": 180,
            "provider": "groq",
            "model": "openai/gpt-oss-120b",
        }

    asyncio.run(run())


def test_transient_429_retries_bounded_then_succeeds(monkeypatch):
    async def run():
        sleeps = []

        async def fake_sleep(sec):
            sleeps.append(sec)

        monkeypatch.setattr("app.agent.provider.asyncio.sleep", fake_sleep)

        p = GroqProvider(mock=True, model="openai/gpt-oss-120b")
        p._mock = False
        attempt = {"n": 0}

        async def fake_create(**kwargs):
            attempt["n"] += 1
            if attempt["n"] == 1:
                raise _FakeRateLimitError("Rate limit reached", retry_after="1.5")
            return _make_groq_response(
                '{"decision": "REOBSERVE", "reason_summary": "Ok", "task_version": 1}'
            )

        p._client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
        )

        decision, _ = await p.generate_decision(
            goal="Test", observation_compact="page", task_context={}, conversation=[], task_version=1
        )
        assert decision["decision"] == "REOBSERVE"
        assert sleeps == [1.5]
        assert attempt["n"] == 2

    asyncio.run(run())


def test_exhausted_quota_does_not_retry(monkeypatch):
    async def run():
        sleeps = []

        async def fake_sleep(sec):
            sleeps.append(sec)

        monkeypatch.setattr("app.agent.provider.asyncio.sleep", fake_sleep)

        p = GroqProvider(mock=True, model="openai/gpt-oss-120b")
        p._mock = False
        calls = {"n": 0}

        async def fake_create(**kwargs):
            calls["n"] += 1
            raise _FakeRateLimitError("Exceeded your current quota / daily limit reached")

        p._client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
        )

        with pytest.raises(ProviderRateLimitError) as exc_info:
            await p.generate_decision(
                goal="Test", observation_compact="page", task_context={}, conversation=[], task_version=1
            )
        assert exc_info.value.quota_exhausted is True
        assert calls["n"] == 1
        assert sleeps == []

    asyncio.run(run())


def test_orchestrator_pauses_resumable_on_rate_limit(monkeypatch):
    async def run():
        monkeypatch.setattr(orch_module, "SETTLE_TIMEOUT", 0)
        events = []

        class Bridge:
            async def broadcast(self, event):
                events.append(event)
                if event["type"] == "AGENT_OBSERVE":
                    agent.on_observation_received({"observationId": "obs-1", "compact": "[1] button Go", "structured": {}})

        class RateLimitedThenCompleteProvider:
            provider_name = "groq"
            model_name = "openai/gpt-oss-120b"

            def __init__(self):
                self.calls = 0

            async def generate_decision(self, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    raise ProviderRateLimitError(
                        "Rate limit reached",
                        provider="groq",
                        model="openai/gpt-oss-120b",
                        retry_after=12.0,
                        quota_exhausted=False,
                    )
                return {"decision": "COMPLETE", "reason_summary": "Recovered", "task_version": 1}, {
                    "tokens_in": 40,
                    "tokens_out": 10,
                    "total_tokens": 50,
                    "provider": "groq",
                    "model": "openai/gpt-oss-120b",
                }

        state = AgentTaskState(goal="Test 429 pause", tab_id=1)
        bridge = Bridge()
        provider = RateLimitedThenCompleteProvider()
        agent = orch_module.Orchestrator(state, bridge, provider)

        task = agent.start()
        try:
            for _ in range(200):
                if any(e["type"] == "TASK_PAUSED" for e in events):
                    break
                await asyncio.sleep(0.005)
            assert state.status == "paused"
            assert any(e["type"] == "TASK_WARNING" and "12s" in e["message"] for e in events)

            agent.resume()
            await asyncio.wait_for(task, 3)
            assert state.status == "completed"
            assert state.request_count == 1
            assert state.total_tokens == 50
            assert state.provider_name == "groq"
            assert state.model_name == "openai/gpt-oss-120b"
        finally:
            agent.stop()

    asyncio.run(run())
