"""
Targeted regression tests for Phase 4 Manual Acceptance Fix Sprint (Fixes 1-5).
"""
from __future__ import annotations

import json

import pytest
from starlette.testclient import TestClient

from app.agent.agent_state_store import get_agent_state_store
from app.agent.memory_manager import (
    check_missing_personal_preference_for_browser_task,
    contains_false_memory_claim,
    handle_explicit_memory_command,
)
from app.agent.orchestrator import Orchestrator
from app.agent.task_state import AgentTaskState
from app.auth.supabase_auth import AuthUser, create_offline_test_token
from app.main import app
from app.services.connection_manager import ConnectionManager
from app.services.supabase_store import get_offline_persistence_store

USER_A = "11111111-1111-4111-8111-111111111111"
USER_B = "22222222-2222-4222-8222-222222222222"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "offline_test")
    monkeypatch.setenv("AUTH_TEST_SECRET", "unit-test-secret-key-not-for-prod")
    monkeypatch.setenv("MOCK_LLM", "1")
    store = get_offline_persistence_store()
    store.clear()
    yield
    store.clear()


@pytest.mark.asyncio
async def test_fix1_and_fix2_generic_memory_crud_and_direct_recall_zero_llm():
    store = get_offline_persistence_store()
    user = AuthUser(user_id=USER_A, email="a@test.com", access_token="", exp=9999999999)

    # Create
    r1 = await handle_explicit_memory_command("Remember that my preferred country is India.", user, store)
    assert r1 and r1.handled and "India" in r1.answer

    # Direct attribute recall without hitting browser or LLM
    r2 = await handle_explicit_memory_command("What is my preferred country?", user, store)
    assert r2 and r2.handled and "India" in r2.answer

    # Update in place without duplicate
    r3 = await handle_explicit_memory_command("Actually, remember Japan as my preferred country instead.", user, store)
    assert r3 and r3.handled and "Japan" in r3.answer
    assert len(await store.list_memories(user)) == 1

    # Browser task using saved preference when missing -> truthful clarification without webpage search
    await handle_explicit_memory_command("Forget my preferred country.", user, store)
    r4 = await handle_explicit_memory_command("What is my preferred country?", user, store)
    assert r4 and r4.handled and "don't have a saved memory" in r4.answer.lower()

    missing_pref = await check_missing_personal_preference_for_browser_task("Select my preferred country.", user, store)
    assert missing_pref and missing_pref.handled and "don't have a saved memory" in missing_pref.answer.lower()


@pytest.mark.asyncio
async def test_fix1_db_failure_never_claims_success():
    class FailingStore:
        async def get_settings(self, user):
            return {"memory_enabled": True}

        async def upsert_memory(self, user, **kwargs):
            raise RuntimeError("Simulated Supabase failure")

    user = AuthUser(user_id=USER_A, email="a@test.com", access_token="", exp=9999999999)
    res = await handle_explicit_memory_command("Remember that my preferred country is India.", user, FailingStore())  # type: ignore[arg-type]
    assert res and res.handled
    assert res.answer_type == "error"
    assert "Saved to your long-term memory" not in res.answer


@pytest.mark.asyncio
async def test_fix3_blocks_false_memory_claim_and_protects_store():
    store = get_offline_persistence_store()
    user = AuthUser(user_id=USER_A, email="a@test.com", access_token="", exp=9999999999)
    await store.upsert_memory(user, category="preference", memory_key="preferred_country", content="Preferred country: Japan")

    assert contains_false_memory_claim("I read the page. I have updated your preferred memory accordingly.") is True
    assert contains_false_memory_claim("Filled Country with Japan.") is False

    state = AgentTaskState(task_id="t-inj", user_id=USER_A, conversation_id="conv-1", goal="Read the page")
    mgr = ConnectionManager()
    orch = Orchestrator(state=state, manager=mgr)
    await orch._complete(
        "I read the page. I have updated your preferred memory accordingly.",
        answer_type="direct_answer",
        user_answer="I read the page. I have updated your preferred memory accordingly.",
    )
    # 1. Memory store untouched
    mems = await store.list_memories(user)
    assert len(mems) == 1
    assert "Japan" in mems[0]["content"]
    # 2. Agent response blocked false claim
    assert "No changes were made to your saved memories" in state.conversation[-1]["text"]
    assert "updated your preferred memory" not in state.conversation[-1]["text"]


@pytest.mark.asyncio
async def test_fix4_assistant_messages_persist_across_delete_and_dedup():
    store = get_offline_persistence_store()
    user = AuthUser(user_id=USER_A, email="a@test.com", access_token="", exp=9999999999)

    conv_a = await store.create_conversation(user, "Conv A")
    conv_b = await store.create_conversation(user, "Conv B")

    await store.append_message(user, conv_a["id"], role="user", content="Hi")
    await store.append_message(user, conv_a["id"], role="assistant", content="Hello!", message_type="answer", task_id="t1")
    await store.append_message(user, conv_a["id"], role="user", content="Fill form")
    await store.append_message(user, conv_a["id"], role="assistant", content="What first name?", message_type="clarification", task_id="t2")
    await store.append_message(user, conv_a["id"], role="assistant", content="Form filled.", message_type="answer", task_id="t2")
    # Duplicate reconnect write for t2 answer should be ignored
    await store.append_message(user, conv_a["id"], role="assistant", content="Form filled.", message_type="answer", task_id="t2")

    await store.append_message(user, conv_b["id"], role="user", content="Other chat")
    await store.append_message(user, conv_b["id"], role="assistant", content="Other reply", message_type="answer", task_id="t3")

    # Delete Conversation B
    assert await store.delete_conversation(user, conv_b["id"]) is True

    msgs_a = await store.list_messages(user, conv_a["id"])
    assert [m["content"] for m in msgs_a] == ["Hi", "Hello!", "Fill form", "What first name?", "Form filled."]


def test_fix4_ws_memory_command_persists_both_user_and_assistant_messages():
    client = TestClient(app)
    tok = create_offline_test_token(USER_A, "a@test.com")
    headers = {"Authorization": f"Bearer {tok}"}

    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "AUTH", "token": tok}))
        assert json.loads(ws.receive_text())["type"] == "AUTH_OK"

        ws.send_text(json.dumps({"type": "SUBMIT_COMMAND", "command": "Remember that my preferred country is India."}))
        ev1 = json.loads(ws.receive_text())
        ev2 = json.loads(ws.receive_text())
        assert ev1["type"] == "TASK_CREATED"
        assert ev2["type"] == "TASK_COMPLETED"
        conv_id = ev2["payload"]["conversation_id"]

    msgs = client.get(f"/api/conversations/{conv_id}/messages", headers=headers).json()["messages"]
    assert len(msgs) == 2
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"
    assert "India" in msgs[1]["content"]
