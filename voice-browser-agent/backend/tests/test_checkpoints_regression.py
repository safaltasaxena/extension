"""
Focused regression tests for Checkpoints A–G (browser perception, independent
element resolution, execution, form filling, clarification/confirmation routing,
and generalization across 3 structurally different HTML pages).
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import pytest

from app.agent import orchestrator as orch_module
from app.agent.agent_state_store import AgentStateStore
from app.agent.provider import format_prioritized_observation
from app.agent.task_state import AgentTaskState
from app.api.ws import _handle_submit_command
from app.services.connection_manager import ConnectionManager
from app.services.task_repository import TaskRepository

ROOT = Path(__file__).resolve().parents[2]
OBS_JS = (ROOT / "extension" / "content" / "observation-engine.js").read_text(encoding="utf-8")
EXEC_JS = (ROOT / "extension" / "content" / "action-executors.js").read_text(encoding="utf-8")
DISP_JS = (ROOT / "extension" / "content" / "action-dispatch.js").read_text(encoding="utf-8")


def test_prioritized_observation_preserves_form_and_footer_past_120_nav_links():
    elements = [
        {"ref": i, "tag": "a", "role": "link", "label": f"Nav Item {i}", "href": f"/nav/{i}", "inViewport": i < 15}
        for i in range(1, 121)
    ]
    elements.extend([
        {"ref": 121, "tag": "input", "role": "textbox", "inputType": "text", "label": "First Name", "inViewport": False},
        {"ref": 122, "tag": "input", "role": "textbox", "inputType": "text", "label": "Last Name", "inViewport": False},
        {"ref": 123, "tag": "input", "role": "textbox", "inputType": "email", "label": "Email", "inViewport": False},
        {"ref": 124, "tag": "select", "role": "combobox", "label": "Country", "options": ["Choose", "India", "USA"], "inViewport": False},
        {"ref": 125, "tag": "a", "role": "link", "label": "References", "href": "#References", "inViewport": False},
        {"ref": 126, "tag": "a", "role": "link", "label": "Privacy Policy", "href": "/privacy", "inViewport": False},
    ])
    obs = {"structured": {"page": {"title": "Big Page", "url": "https://example.test"}, "elements": elements}}

    form_view = format_prioritized_observation(obs, goal="Fill first name John, last name Smith, email, country India")
    for expected in ("[121]", "First Name", "[122]", "Last Name", "[123]", "Email", "[124]", "Country", "India"):
        assert expected in form_view

    privacy_view = format_prioritized_observation(obs, goal="Open the Privacy Policy link")
    assert "[126]" in privacy_view and "Privacy Policy" in privacy_view

    refs_view = format_prioritized_observation(obs, goal="Jump to References")
    assert "[125]" in refs_view and "References" in refs_view


def test_clarification_and_confirmation_route_to_active_task_without_cancelling():
    async def run():
        manager = ConnectionManager()
        repo = TaskRepository()
        store = AgentStateStore()
        state = AgentTaskState(goal="Fill form", tab_id=55)
        state.status = "waiting_for_input"
        store.create(state)

        class DummyProvider:
            provider_name = "stub"
            model_name = "stub"

        orch = orch_module.Orchestrator(state, manager, DummyProvider())
        orch_module._orchestrators[state.task_id] = orch

        class DummyWS:
            async def send_text(self, txt):
                pass

        await _handle_submit_command(
            {"type": "SUBMIT_COMMAND", "command": "John Smith", "tabId": 55},
            DummyWS(), manager, repo, store,
        )
        assert not state.cancelled
        assert not state.superseded
        assert any(m["text"] == "John Smith" for m in state.conversation)

        # Now test waiting_for_approval voice/text confirmation
        approval = state.request_approval("click", {"action": "click"}, "Submit form", target="https://example.test")
        await _handle_submit_command(
            {"type": "SUBMIT_COMMAND", "command": "Yes", "tabId": 55},
            DummyWS(), manager, repo, store,
        )
        assert not state.cancelled
        assert approval.approved is True
        orch_module.remove_orchestrator(state.task_id)

    asyncio.run(run())


def test_real_browser_generalization_across_three_distinct_pages():
    pages = [
        # 1. Standard <label for=...> form + footer Privacy Policy
        """<!doctype html><html><body>
        <nav>""" + "".join(f'<a href="/n{i}">Nav {i}</a>' for i in range(40)) + """</nav>
        <form>
          <label for="fn">First Name</label><input id="fn" type="text">
          <label for="ln">Last Name</label><input id="ln" type="text">
          <label for="em">Email</label><input id="em" type="email">
          <label for="co">Country</label><select id="co"><option>USA</option><option>India</option></select>
        </form>
        <a href="#refs">References</a>
        <footer><a href="/privacy">Privacy Policy</a></footer>
        </body></html>""",
        # 2. Placeholder-only + wrapped label form
        """<!doctype html><html><body>
        <form>
          <input placeholder="First Name" type="text">
          <input placeholder="Last Name" type="text">
          <label>Email <input type="email"></label>
          <select aria-label="Country"><option value="US">United States</option><option value="IN">India</option></select>
        </form>
        <a href="/privacy-policy">Privacy Policy</a>
        </body></html>""",
        # 3. ARIA-labeled + sticky form
        """<!doctype html><html><body>
        <div style="position:sticky;top:0"><a href="#References">References</a></div>
        <div>
          <input aria-label="First name" type="text">
          <input aria-label="Last name" type="text">
          <input aria-label="Email" type="email">
          <select aria-label="Country"><option>Canada</option><option>India</option></select>
        </div>
        </body></html>""",
    ]

    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for idx, html in enumerate(pages):
            page = browser.new_page()
            page.set_content(html)
            page.add_script_tag(content=OBS_JS)
            page.add_script_tag(content=EXEC_JS)
            page.add_script_tag(content=DISP_JS)

            snap = page.evaluate("() => window.__vba.observation.extractSnapshot()")
            prompt_obs = format_prioritized_observation(
                snap, goal="Fill first name John, last name Smith, email john@example.com, country India"
            )
            els = snap["structured"]["elements"]
            by_label = {(e.get("label") or "").lower(): e for e in els}

            fn = next(e for k, e in by_label.items() if "first" in k)
            ln = next(e for k, e in by_label.items() if "last" in k)
            em = next(e for k, e in by_label.items() if "email" in k)
            co = next(e for k, e in by_label.items() if "country" in k)

            assert f"[{fn['ref']}]" in prompt_obs
            assert f"[{ln['ref']}]" in prompt_obs
            assert f"[{em['ref']}]" in prompt_obs
            assert f"[{co['ref']}]" in prompt_obs

            obs_id = snap["observationId"]
            for ref, act, val in [
                (fn["ref"], "FILL", "John"),
                (ln["ref"], "FILL", "Smith"),
                (em["ref"], "FILL", "john@example.com"),
                (co["ref"], "SELECT", "India"),
            ]:
                res = page.evaluate(
                    "(a) => window.__vba.dispatcher.dispatchAction(a)",
                    {"action": act, "ref": ref, "observationId": obs_id, "params": {"value": val}},
                )
                assert res["status"] == "verified", f"Page {idx+1} failed {act} on {ref}: {res}"
                obs_id = res["observation"]["observationId"]

            page.close()
        browser.close()
