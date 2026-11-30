"""
Genuine End-to-End Extension Test Harness (Mode A: Offline Scripted, Mode B: Live AI).

Pipeline tested:
  Playwright enters command into extension React UI
  -> Real WebSocket -> Real FastAPI backend -> Provider (scripted or live Groq)
  -> Real service worker -> Real content scripts -> Real Chromium DOM
  -> Playwright independently verifies DOM state, URLs, and artifacts.

Usage (from voice-browser-agent/):
  backend\\.venv\\Scripts\\python.exe e2e\\test_extension_e2e.py --mode offline
  backend\\.venv\\Scripts\\python.exe e2e\\test_extension_e2e.py --mode live
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "extension"
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
ARTIFACTS_DIR = ROOT / "e2e" / "artifacts"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def _write_fixtures(fixture_dir: Path) -> None:
    nav_links = "\n".join(f'<a href="/nav/{i}">Menu Item {i}</a>' for i in range(1, 75))
    (fixture_dir / "index.html").write_text(
        f"""<!doctype html><html><head><title>E2E Portal</title></head><body>
<header><nav>{nav_links}</nav></header>
<main>
  <h1>Welcome to E2E Portal</h1>
  <p>Explore our portal or fill out the contact form.</p>
  <a href="#References">References</a>
  <a href="contact.html">Contact Us</a>
  <a href="dynamic.html">Dynamic App</a>
  <div style="height: 900px;">Spacer</div>
  <h2 id="References">References</h2>
  <p>Reference 1: Official Specification.</p>
</main>
<footer>
  <a href="/terms">Terms of Service</a>
  <a href="privacy.html">Privacy Policy</a>
  <a href="privacy.html" target="_blank">Privacy Policy (New Tab)</a>
</footer>
</body></html>""",
        encoding="utf-8",
    )
    many_links = "\n".join(f'<a href="/m/{i}">Nav {i}</a>' for i in range(1, 421))
    (fixture_dir / "long_menu.html").write_text(
        f"""<!doctype html><html><head><title>Long Menu Portal</title></head><body>
<nav>{many_links}</nav>
<main>
  <h1>Overview</h1><p>Overview section content for testing.</p>
  <h2>Security</h2><p>Security section content with redaction details.</p>
</main>
<footer><a href="privacy.html">Deep Footer Privacy</a></footer>
</body></html>""",
        encoding="utf-8",
    )
    (fixture_dir / "privacy.html").write_text(
        """<!doctype html><html><head><title>Privacy Policy</title></head><body>
<h1>Privacy Policy</h1>
<p>We collect zero unnecessary personal data. Passwords and tokens are never logged. Contact privacy@example.test.</p>
<a href="index.html">Back Home</a>
</body></html>""",
        encoding="utf-8",
    )
    many_links = "\n".join(f'<a href="/m/{i}">Nav {i}</a>' for i in range(1, 421))
    (fixture_dir / "long_menu.html").write_text(
        f"""<!doctype html><html><head><title>Long Menu Portal</title></head><body>
<nav>{many_links}</nav>
<main>
  <h1>Overview</h1><p>Overview section content for testing.</p>
  <h2>Security</h2><p>Security section content with redaction details.</p>
</main>
<footer><a href="privacy.html">Deep Footer Privacy</a></footer>
</body></html>""",
        encoding="utf-8",
    )
    (fixture_dir / "contact.html").write_text(
        """<!doctype html><html><head><title>Contact Form</title></head><body>
<h1>Contact Us</h1>
<form id="contactForm" onsubmit="event.preventDefault(); document.getElementById('submittedBanner').textContent='SUBMITTED:' + document.getElementById('fn').value;">
  <div><label for="fn">First Name</label><input id="fn" type="text" /></div>
  <div><label for="ln">Last Name</label><input id="ln" type="text" /></div>
  <div><label for="em">Email</label><input id="em" type="email" /></div>
  <div><label for="co">Country</label>
    <select id="co"><option value="">Select...</option><option value="IN">India</option><option value="JP">Japan</option><option value="US">United States</option></select>
  </div>
  <button id="submitBtn" type="submit">Submit Enquiry</button>
</form>
<div id="submittedBanner"></div>
</body></html>""",
        encoding="utf-8",
    )
    many_links = "\n".join(f'<a href="/m/{i}">Nav {i}</a>' for i in range(1, 421))
    (fixture_dir / "long_menu.html").write_text(
        f"""<!doctype html><html><head><title>Long Menu Portal</title></head><body>
<nav>{many_links}</nav>
<main>
  <h1>Overview</h1><p>Overview section content for testing.</p>
  <h2>Security</h2><p>Security section content with redaction details.</p>
</main>
<footer><a href="privacy.html">Deep Footer Privacy</a></footer>
</body></html>""",
        encoding="utf-8",
    )
    (fixture_dir / "dynamic.html").write_text(
        """<!doctype html><html><head><title>Dynamic App</title></head><body>
<h1>Dynamic Controls</h1>
<div>
  <label for="ctrlInput">Controlled Name</label>
  <input id="ctrlInput" type="text" />
  <span id="ctrlMirror"></span>
</div>
<div>
  <label for="agreeBox">Agree Terms</label>
  <input id="agreeBox" type="checkbox" />
  <label for="radioEmail">Prefer Email</label>
  <input id="radioEmail" type="radio" name="pref" value="email" />
</div>
<button id="openModalBtn" type="button">Open Settings Modal</button>
<div id="modalRoot"></div>
<script>
  const inp = document.getElementById('ctrlInput');
  inp.addEventListener('input', (e) => {
    document.getElementById('ctrlMirror').textContent = 'MIRROR:' + e.target.value;
  });
  document.getElementById('openModalBtn').addEventListener('click', () => {
    setTimeout(() => {
      const d = document.createElement('div');
      d.setAttribute('role', 'dialog');
      d.innerHTML = '<p>Settings Modal</p><button id="closeModalBtn" type="button">Close Modal</button>';
      document.getElementById('modalRoot').appendChild(d);
      document.getElementById('closeModalBtn').addEventListener('click', () => {
        document.getElementById('modalRoot').innerHTML = '<div id="modalClosed">CLOSED</div>';
      });
    }, 250);
  });
</script>
</body></html>""",
        encoding="utf-8",
    )
    many_links = "\n".join(f'<a href="/m/{i}">Nav {i}</a>' for i in range(1, 421))
    (fixture_dir / "long_menu.html").write_text(
        f"""<!doctype html><html><head><title>Long Menu Portal</title></head><body>
<nav>{many_links}</nav>
<main>
  <h1>Overview</h1><p>Overview section content for testing.</p>
  <h2>Security</h2><p>Security section content with redaction details.</p>
</main>
<footer><a href="privacy.html">Deep Footer Privacy</a></footer>
</body></html>""",
        encoding="utf-8",
    )


def _wait_backend(port: int, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Backend on port {port} did not become healthy within {timeout}s")


def _push_script(script_path: Path, decisions: list[dict]) -> None:
    script_path.write_text(json.dumps(decisions), encoding="utf-8")


def _wait_for_task_done(port: int, prev_ids: set[str], timeout_ms: int = 15000) -> dict:
    deadline = time.time() + timeout_ms / 1000.0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/tasks", timeout=1) as r:
                tasks = json.loads(r.read().decode())
            new_tasks = [t for t in tasks if t["task_id"] not in prev_ids]
            if new_tasks:
                latest = new_tasks[-1]
                if latest["status"] in ("completed", "failed", "cancelled"):
                    return latest
        except Exception:
            pass
        time.sleep(0.2)
    raise TimeoutError("Task did not reach terminal state in time")


def _current_task_ids(port: int) -> set[str]:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/tasks", timeout=1) as r:
            return {t["task_id"] for t in json.loads(r.read().decode())}
    except Exception:
        return set()


def run_offline_suite(skip_build: bool = False) -> int:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    if not skip_build:
        print("[E2E] Building extension frontend...", flush=True)
        subprocess.run(
            ["npx", "vite", "build"],
            cwd=str(FRONTEND_DIR),
            shell=True,
            check=True,
        )

    backend_port = _free_port()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        fixture_dir = tmp_path / "fixtures"
        fixture_dir.mkdir()
        _write_fixtures(fixture_dir)
        script_file = tmp_path / "mock_script.json"
        _push_script(script_file, [])

        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=str(fixture_dir)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base_url = f"http://127.0.0.1:{server.server_port}"

        env = os.environ.copy()
        env["MOCK_LLM"] = "1"
        env["MOCK_SCRIPT_FILE"] = str(script_file)
        backend_log = open(ARTIFACTS_DIR / "backend_offline.log", "w", encoding="utf-8")
        proc = subprocess.Popen(
            [str(BACKEND_DIR / ".venv" / "Scripts" / "python.exe"), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(backend_port)],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=backend_log,
            stderr=subprocess.STDOUT,
        )

        passed = 0
        failed = 0
        results: list[tuple[str, bool, str]] = []

        def check(name: str, fn):
            nonlocal passed, failed
            try:
                fn()
                passed += 1
                results.append((name, True, "OK"))
                print(f"PASS: {name}", flush=True)
            except Exception as exc:
                import traceback
                failed += 1
                results.append((name, False, repr(exc)))
                print(f"FAIL: {name} -> {exc!r}", flush=True)
                traceback.print_exc()

        try:
            _wait_backend(backend_port)
            profile_dir = tmp_path / "chrome_profile"
            with sync_playwright() as pw:
                ctx = pw.chromium.launch_persistent_context(
                    str(profile_dir),
                    channel="chromium",
                    headless=False,
                    args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"],
                )
                try:
                    worker = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=20000)
                    eid = worker.url.split("/")[2]
                    panel = ctx.new_page()
                    panel.goto(f"chrome-extension://{eid}/sidepanel/index.html")
                    # Point extension to our isolated test backend port & seed offline test session.
                    panel.evaluate(
                        "(wsUrl) => chrome.storage.local.set({ backendWsUrl: wsUrl, vba_supabase_session: { access_token: 'offline-e2e-token', refresh_token: 'offline-refresh', expires_at: Math.floor(Date.now()/1000) + 86400, user: { id: '00000000-0000-4000-8000-000000000001', email: 'offline@local.test' } } })",
                        f"ws://127.0.0.1:{backend_port}/ws",
                    )
                    # Give service worker a moment to reconnect to the isolated backend port.
                    time.sleep(0.6)
                    panel.reload()
                    # Wait for Connected status in UI.
                    panel.get_by_text("Backend connected", exact=False).wait_for(timeout=15000)

                    page = ctx.new_page()
                    page.goto(f"{base_url}/index.html")
                    page.bring_to_front()
                    tab_id = panel.evaluate(
                        "(u) => chrome.tabs.query({}).then(ts => ts.find(t => t.url === u)?.id)",
                        page.url,
                    )
                    assert tab_id is not None, "Target tab ID not found"
                    panel.evaluate("(id) => chrome.runtime.sendMessage({ type: 'SET_ACTIVE_TAB', tabId: id })", tab_id)

                    def submit_ui(text: str):
                        inp = panel.get_by_label("Command input")
                        inp.fill(text)
                        panel.get_by_label("Send command").click()

                    # CP 1: Greeting without browser observation
                    def cp1_greeting():
                        prev = _current_task_ids(backend_port)
                        submit_ui("Hi, what can you do?")
                        latest = _wait_for_task_done(backend_port, prev, 10000)
                        assert latest["status"] == "completed", f"Greeting status={latest['status']}"
                        assert latest["step_count"] == 0, f"Greeting ran {latest['step_count']} browser steps!"

                    # CP 2 & 11: Privacy Policy link + read_page + go_back
                    def cp2_privacy_and_read():
                        # Find Privacy Policy ref dynamically from real extension observation
                        obs = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        priv_ref = next(e["ref"] for e in obs["structured"]["elements"] if e.get("label") == "Privacy Policy")
                        _push_script(script_file, [
                            {"decision": "ACT", "action": {"type": "click", "ref": priv_ref, "params": {}}, "reason_summary": "Open Privacy Policy", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "read_page", "ref": None, "params": {}}, "reason_summary": "Read privacy policy", "task_version": 1},
                            {"decision": "COMPLETE", "reason_summary": "Opened Privacy Policy and read its content.", "task_version": 1},
                        ])
                        prev = _current_task_ids(backend_port)
                        submit_ui("Open this website's privacy policy and summarize it.")
                        latest = _wait_for_task_done(backend_port, prev, 15000)
                        assert latest["status"] == "completed", f"CP2 failed: {latest}"
                        page.wait_for_url("**/privacy.html", timeout=3000)
                        assert "privacy.html" in page.url, f"Expected privacy.html, got {page.url}"
                        assert "Privacy Policy" in page.title()

                    # CP 4, 6, 7, 9: Form filling (batch + correction + consequential approval)
                    def cp4_6_7_9_form_and_approval():
                        page.goto(f"{base_url}/contact.html")
                        page.bring_to_front()
                        obs = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        els = obs["structured"]["elements"]
                        fn_ref = next(e["ref"] for e in els if e.get("label") == "First Name")
                        ln_ref = next(e["ref"] for e in els if e.get("label") == "Last Name")
                        em_ref = next(e["ref"] for e in els if e.get("label") == "Email")
                        co_ref = next(e["ref"] for e in els if e.get("label") == "Country")
                        sub_ref = next(e["ref"] for e in els if e.get("label") == "Submit Enquiry")

                        _push_script(script_file, [
                            {
                                "decision": "ACT",
                                "actions": [
                                    {"type": "fill", "ref": fn_ref, "params": {"value": "John"}},
                                    {"type": "fill", "ref": ln_ref, "params": {"value": "Smith"}},
                                    {"type": "fill", "ref": em_ref, "params": {"value": "john@example.com"}},
                                    {"type": "select", "ref": co_ref, "params": {"value": "India"}},
                                ],
                                "reason_summary": "Fill contact fields",
                                "task_version": 1,
                            },
                            {"decision": "COMPLETE", "reason_summary": "Filled all 4 fields without submitting.", "task_version": 1},
                        ])
                        prev = _current_task_ids(backend_port)
                        submit_ui("Fill first name as John, last name as Smith, email as john@example.com and country as India.")
                        latest = _wait_for_task_done(backend_port, prev, 15000)
                        assert latest["status"] == "completed", f"CP6 failed: {latest}"
                        assert page.locator("#fn").input_value() == "John"
                        assert page.locator("#ln").input_value() == "Smith"
                        assert page.locator("#em").input_value() == "john@example.com"
                        assert page.locator("#co").input_value() == "IN"
                        assert page.locator("#submittedBanner").inner_text() == ""

                        # Now test consequential Submit approval -> Approve executes once
                        obs2 = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        _push_script(script_file, [
                            {"decision": "ACT", "action": {"type": "click", "ref": sub_ref, "params": {}}, "reason_summary": "Submit Enquiry form", "task_version": 1},
                            {"decision": "COMPLETE", "reason_summary": "Submitted enquiry.", "task_version": 1},
                        ])
                        prev2 = _current_task_ids(backend_port)
                        submit_ui("Submit the enquiry form.")
                        try:
                            panel.get_by_role("button", name="✓ Approve").wait_for(timeout=10000)
                        except Exception:
                            panel.screenshot(path=str(ARTIFACTS_DIR / "cp4_approval_timeout.png"))
                            with urllib.request.urlopen(f"http://127.0.0.1:{backend_port}/tasks") as r:
                                print("TASKS_AT_APPROVAL_TIMEOUT:", r.read().decode(), flush=True)
                            raise
                        assert page.locator("#submittedBanner").inner_text() == ""
                        panel.get_by_role("button", name="✓ Approve").click()
                        latest2 = _wait_for_task_done(backend_port, prev2, 15000)
                        assert latest2["status"] == "completed", f"Approval failed: {latest2}"
                        assert page.locator("#submittedBanner").inner_text() == "SUBMITTED:John"

                    # CP 5: Clarification + reply via main CommandInput resumes without cancelling
                    def cp5_clarification_resume():
                        page.goto(f"{base_url}/contact.html")
                        obs = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        fn_ref = next(e["ref"] for e in obs["structured"]["elements"] if e.get("label") == "First Name")
                        _push_script(script_file, [
                            {"decision": "ASK_USER", "question": "What first name should I fill?", "reason_summary": "Missing first name", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "fill", "ref": fn_ref, "params": {"value": "Alice"}}, "reason_summary": "Fill Alice", "task_version": 2},
                            {"decision": "COMPLETE", "reason_summary": "Filled Alice", "task_version": 2},
                        ])
                        prev = _current_task_ids(backend_port)
                        submit_ui("Fill my first name.")
                        panel.get_by_text("What first name should I fill?").first.wait_for(timeout=10000)
                        submit_ui("Alice")
                        latest = _wait_for_task_done(backend_port, prev, 15000)
                        assert latest["status"] == "completed", f"CP5 failed: {latest}"
                        assert page.locator("#fn").input_value() == "Alice"

                    # CP 3: In-page References navigation using find_elements
                    def cp3_references():
                        page.goto(f"{base_url}/index.html")
                        page.bring_to_front()
                        obs = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        els = obs["structured"]["elements"]
                        ref_link = next(e["ref"] for e in els if "References" in (e.get("label") or ""))
                        _push_script(script_file, [
                            {"decision": "ACT", "action": {"type": "find_elements", "ref": None, "params": {"query": "References"}}, "reason_summary": "Search for References link", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "click", "ref": ref_link, "params": {}}, "reason_summary": "Click References link", "task_version": 1},
                            {"decision": "COMPLETE", "reason_summary": "Navigated to References section.", "task_version": 1},
                        ])
                        prev = _current_task_ids(backend_port)
                        submit_ui("Take me to the References section.")
                        latest = _wait_for_task_done(backend_port, prev, 15000)
                        assert latest["status"] == "completed", f"CP3 failed: {latest}"
                        try:
                            page.wait_for_function("() => location.hash === '#References'", timeout=3000)
                        except Exception:
                            raise AssertionError(f"Expected #References in URL (ref={ref_link}), got {page.url}")

                    # CP 8: Multi-step navigation & go_back
                    def cp8_multistep_and_goback():
                        page.goto(f"{base_url}/index.html")
                        page.bring_to_front()
                        obs = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        contact_ref = next(e["ref"] for e in obs["structured"]["elements"] if "Contact Us" in (e.get("label") or ""))
                        _push_script(script_file, [
                            {"decision": "ACT", "action": {"type": "click", "ref": contact_ref, "params": {}}, "reason_summary": "Open Contact Us", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "go_back", "ref": None, "params": {}}, "reason_summary": "Go back to portal", "task_version": 1},
                            {"decision": "COMPLETE", "reason_summary": "Returned to E2E Portal.", "task_version": 1},
                        ])
                        prev = _current_task_ids(backend_port)
                        submit_ui("Open Contact Us and then go back.")
                        latest = _wait_for_task_done(backend_port, prev, 15000)
                        assert latest["status"] == "completed", f"CP8 failed: {latest}"
                        assert "index.html" in page.url, f"Expected index.html after go_back, got {page.url}"

                    # CP 9 & 10: Pause/Resume + Live Correction
                    def cp9_10_pause_resume_and_correction():
                        page.goto(f"{base_url}/contact.html")
                        page.bring_to_front()
                        obs = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        els = obs["structured"]["elements"]
                        fn_ref = next(e["ref"] for e in els if e.get("label") == "First Name")
                        ln_ref = next(e["ref"] for e in els if e.get("label") == "Last Name")
                        _push_script(script_file, [
                            {"decision": "ACT", "action": {"type": "wait_for_state", "ref": None, "params": {"timeout": 8000, "selector": "#never_exists"}}, "reason_summary": "Waiting for form readiness", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "fill", "ref": fn_ref, "params": {"value": "John"}}, "reason_summary": "Fill John", "task_version": 1},
                            {"decision": "COMPLETE", "reason_summary": "Filled John", "task_version": 1},
                        ])
                        prev = _current_task_ids(backend_port)
                        submit_ui("Fill first name as John.")
                        pause_btn = panel.get_by_role("button", name="⏸ Pause")
                        try:
                            pause_btn.wait_for(timeout=5000)
                        except Exception:
                            panel.screenshot(path=str(ARTIFACTS_DIR / "cp10_timeout.png"))
                            with urllib.request.urlopen(f"http://127.0.0.1:{backend_port}/tasks") as r:
                                print("CP10_TASKS:", r.read().decode(), flush=True)
                            raise
                        pause_btn.click()
                        time.sleep(0.5)
                        assert page.locator("#fn").input_value() == "", "Action executed while paused!"
                        panel.get_by_role("button", name="▶ Resume").click()
                        latest = _wait_for_task_done(backend_port, prev, 15000)
                        assert latest["status"] == "completed", f"CP10 pause/resume failed: {latest}"
                        assert page.locator("#fn").input_value() == "John"

                        # CP 9: Live correction redirects waiting task to fill Last Name instead
                        _push_script(script_file, [
                            {"decision": "ASK_USER", "question": "What value for first name?", "reason_summary": "Clarify first name", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "fill", "ref": ln_ref, "params": {"value": "Doe"}}, "reason_summary": "Fill last name Doe instead", "task_version": 2},
                            {"decision": "COMPLETE", "reason_summary": "Filled Doe.", "task_version": 2},
                        ])
                        prev_c = _current_task_ids(backend_port)
                        submit_ui("Fill first name.")
                        panel.get_by_text("What value for first name?").first.wait_for(timeout=10000)
                        submit_ui("Actually fill last name as Doe instead.")
                        latest_c = _wait_for_task_done(backend_port, prev_c, 15000)
                        assert latest_c["status"] == "completed", f"CP9 correction failed: {latest_c}"
                        assert page.locator("#ln").input_value() == "Doe"

                    # CP 12: Generalization (target=_blank new tab + dynamic delayed modal & controlled input)
                    def cp12_generalization():
                        page.goto(f"{base_url}/dynamic.html")
                        page.bring_to_front()
                        obs = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        els = obs["structured"]["elements"]
                        ctrl_ref = next(e["ref"] for e in els if e.get("label") == "Controlled Name")
                        modal_btn_ref = next(e["ref"] for e in els if "Open Settings Modal" in (e.get("label") or ""))
                        _push_script(script_file, [
                            {"decision": "ACT", "action": {"type": "fill", "ref": ctrl_ref, "params": {"value": "Jane"}}, "reason_summary": "Fill controlled input", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "click", "ref": modal_btn_ref, "params": {}}, "reason_summary": "Open delayed modal", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "read_page", "ref": None, "params": {}}, "reason_summary": "Read modal text", "task_version": 1},
                            {"decision": "COMPLETE", "reason_summary": "Verified dynamic modal and controlled input.", "task_version": 1},
                        ])
                        prev = _current_task_ids(backend_port)
                        submit_ui("Type Jane and open the settings modal.")
                        latest = _wait_for_task_done(backend_port, prev, 15000)
                        assert latest["status"] == "completed", f"CP12 dynamic failed: {latest}"
                        assert page.locator("#ctrlMirror").inner_text() == "MIRROR:Jane"
                        page.locator('[role="dialog"]').wait_for(timeout=3000)

                        # Also test target="_blank" new-tab tracking
                        page.goto(f"{base_url}/index.html")
                        page.bring_to_front()
                        obs_idx = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        newtab_ref = next(e["ref"] for e in obs_idx["structured"]["elements"] if "Privacy Policy (New Tab)" in (e.get("label") or ""))
                        _push_script(script_file, [
                            {"decision": "ACT", "action": {"type": "click", "ref": newtab_ref, "params": {}}, "reason_summary": "Open privacy policy in new tab", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "read_page", "ref": None, "params": {}}, "reason_summary": "Read new tab page", "task_version": 1},
                            {"decision": "COMPLETE", "reason_summary": "Read privacy policy in new tab.", "task_version": 1},
                        ])
                        prev_nt = _current_task_ids(backend_port)
                        submit_ui("Open Privacy Policy (New Tab) and read it.")
                        latest_nt = _wait_for_task_done(backend_port, prev_nt, 15000)
                        assert latest_nt["status"] == "completed", f"CP12 new-tab failed: {latest_nt}"
                        deadline_nt = time.time() + 4.0
                        while time.time() < deadline_nt and not any("privacy.html" in p.url for p in ctx.pages):
                            page.wait_for_timeout(200)
                        assert any("privacy.html" in p.url for p in ctx.pages), f"New tab privacy.html not opened (ref={newtab_ref}, pages={[p.url for p in ctx.pages]})"

                    def cp_b_checkbox_discovery_headings_xss():
                        # 1. Checkbox + Radio + Uncheck without TypeError
                        page.goto(f"{base_url}/dynamic.html")
                        page.bring_to_front()
                        panel.evaluate("(id) => chrome.runtime.sendMessage({ type: 'SET_ACTIVE_TAB', tabId: id })", tab_id)
                        page.wait_for_timeout(300)
                        obs = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        els = (obs or {}).get("structured", {}).get("elements") or []
                        cb_match = [e["ref"] for e in els if "Agree Terms" in (e.get("label") or "")]
                        rd_match = [e["ref"] for e in els if "Prefer Email" in (e.get("label") or "")]
                        assert cb_match and rd_match, f"Missing checkbox/radio in obs: url={page.url}, els={els}"
                        cb_ref, rd_ref = cb_match[0], rd_match[0]
                        _push_script(script_file, [
                            {"decision": "ACT", "action": {"type": "check", "ref": cb_ref, "params": {}}, "reason_summary": "Check agree", "task_version": 1},
                            {"decision": "ACT", "action": {"type": "check", "ref": rd_ref, "params": {}}, "reason_summary": "Select radio email", "task_version": 1},
                            {"decision": "COMPLETE", "reason_summary": "Checked box and radio.", "answer": "## Result\n- <script>window.__xss=1</script> checked", "answer_type": "summary", "task_version": 1},
                        ])
                        prev = _current_task_ids(backend_port)
                        submit_ui("Check agree and select Prefer Email.")
                        latest = _wait_for_task_done(backend_port, prev, 15000)
                        assert latest["status"] == "completed", f"Checkbox/radio failed: {latest}"
                        assert page.locator("#agreeBox").is_checked() is True, "agreeBox not checked"
                        assert page.locator("#radioEmail").is_checked() is True, "radioEmail not checked"
                        # XSS check: script tag rendered as text, never executed in panel
                        assert panel.evaluate("() => window.__xss || 0") == 0, "XSS executed!"
                        assert panel.locator("script").count() <= 1, f"Unexpected script tags: {panel.locator('script').count()}"

                        # 2. Beyond-400 DOM discovery + structured headings
                        page.goto(f"{base_url}/long_menu.html")
                        page.bring_to_front()
                        obs_lm = panel.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type:'DIAG_OBSERVE', tabId:id}, r))", tab_id)
                        assert len(obs_lm["structured"]["elements"]) == 400, f"Expected 400 elements, got {len(obs_lm['structured']['elements'])}"
                        assert not any("Deep Footer Privacy" in (e.get("label") or "") for e in obs_lm["structured"]["elements"]), "Deep Footer Privacy should be beyond 400"
                        find_res = panel.evaluate(
                            "(id) => new Promise(r => chrome.tabs.sendMessage(id, {type:'EXECUTE_ACTION', action:{action:'find_elements', params:{query:'Deep Footer Privacy'}}}, r))",
                            tab_id,
                        )
                        matches = find_res["result"]["matches"]
                        assert len(matches) == 1 and matches[0]["ref"] > 400, f"Expected ref > 400, got {find_res}"
                        deep_ref = matches[0]["ref"]
                        read_res = panel.evaluate(
                            "(id) => new Promise(r => chrome.tabs.sendMessage(id, {type:'EXECUTE_ACTION', action:{action:'read_page', params:{}}}, r))",
                            tab_id,
                        )
                        secs = read_res["result"].get("sections") or []
                        assert len(secs) >= 2 and secs[0]["heading"] == "Overview" and secs[1]["heading"] == "Security", f"Bad sections: {secs}"
                        click_res = panel.evaluate(
                            "([id, r]) => new Promise(cb => chrome.tabs.sendMessage(id, {type:'EXECUTE_ACTION', action:{action:'click', ref:r, params:{}}}, cb))",
                            [tab_id, deep_ref],
                        )
                        assert click_res["status"] == "executed", f"Click failed: {click_res}"
                        page.wait_for_url("**/privacy.html", timeout=4000)

                    check("CP1: Greeting without browser observation", cp1_greeting)
                    check("CP2+11: Privacy Policy navigation & read_page", cp2_privacy_and_read)
                    check("CP3: In-page References & find_elements", cp3_references)
                    check("CP4+6+7: Multi-field form fill & approval gate", cp4_6_7_9_form_and_approval)
                    check("CP5: Clarification via main input resumes task", cp5_clarification_resume)
                    check("CP8: Multi-step navigation & go_back", cp8_multistep_and_goback)
                    check("CP9+10: Pause/resume & live correction", cp9_10_pause_resume_and_correction)
                    check("CP12: Generalization (controlled input, delayed modal, new tab)", cp12_generalization)
                    check("CP-B: Checkbox/radio, >400 discovery, headings & XSS safety", cp_b_checkbox_discovery_headings_xss)

                    panel.screenshot(path=str(ARTIFACTS_DIR / "offline_panel_final.png"))
                finally:
                    ctx.close()
        finally:
            proc.terminate()
            proc.wait(timeout=5)
            backend_log.close()
            server.shutdown()
            server.server_close()

    print(f"\nOFFLINE E2E RESULT: {passed} passed, {failed} failed", flush=True)
    return 1 if failed else 0


def run_live_suite(skip_build: bool = False, provider: str | None = None, only: set[str] | None = None) -> int:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    if not skip_build:
        subprocess.run(["npx", "vite", "build"], cwd=str(FRONTEND_DIR), shell=True, check=True)

    backend_port = _free_port()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        fixture_dir = tmp_path / "fixtures"
        fixture_dir.mkdir()
        _write_fixtures(fixture_dir)
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=str(fixture_dir)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base_url = f"http://127.0.0.1:{server.server_port}"

        env = os.environ.copy()
        env.pop("MOCK_LLM", None)
        env.pop("MOCK_GEMINI", None)
        env.pop("MOCK_SCRIPT_FILE", None)
        if provider:
            env["LLM_PROVIDER"] = provider
        backend_log = open(ARTIFACTS_DIR / "backend_live.log", "w", encoding="utf-8")
        proc = subprocess.Popen(
            [str(BACKEND_DIR / ".venv" / "Scripts" / "python.exe"), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(backend_port)],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=backend_log,
            stderr=subprocess.STDOUT,
        )
        passed = 0
        failed = 0
        try:
            _wait_backend(backend_port)
            with sync_playwright() as pw:
                ctx = pw.chromium.launch_persistent_context(
                    str(tmp_path / "chrome_live"),
                    channel="chromium",
                    headless=False,
                    args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"],
                )
                try:
                    worker = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=20000)
                    eid = worker.url.split("/")[2]
                    panel = ctx.new_page()
                    panel.goto(f"chrome-extension://{eid}/sidepanel/index.html")
                    panel.evaluate("(wsUrl) => chrome.storage.local.set({ backendWsUrl: wsUrl })", f"ws://127.0.0.1:{backend_port}/ws")
                    panel.reload()
                    panel.get_by_text("Backend connected", exact=False).wait_for(timeout=15000)

                    page = ctx.new_page()
                    page.goto(f"{base_url}/contact.html", wait_until="domcontentloaded")
                    page.bring_to_front()
                    tab_id = panel.evaluate("(u) => chrome.tabs.query({}).then(ts => ts.find(t => t.url === u)?.id)", page.url)
                    panel.evaluate("(id) => chrome.runtime.sendMessage({ type: 'SET_ACTIVE_TAB', tabId: id })", tab_id)

                    def submit_ui(text: str):
                        inp = panel.get_by_label("Command input")
                        inp.fill(text)
                        panel.get_by_label("Send command").click()

                    def live_check(name: str, fn):
                        nonlocal passed, failed
                        try:
                            fn()
                            passed += 1
                        except Exception as exc:
                            failed += 1
                            print(f"FAIL: {name} -> {exc}", flush=True)
                            panel.screenshot(path=str(ARTIFACTS_DIR / f"live_fail_{passed + failed}.png"))
                            # Clean up any non-terminal task so subsequent live checks start fresh.
                            try:
                                with urllib.request.urlopen(f"http://127.0.0.1:{backend_port}/tasks", timeout=2) as r:
                                    for t in json.loads(r.read().decode()):
                                        if t["status"] not in ("completed", "failed", "cancelled"):
                                            req = urllib.request.Request(
                                                f"http://127.0.0.1:{backend_port}/tasks/{t['task_id']}/cancel",
                                                method="POST",
                                            )
                                            urllib.request.urlopen(req, timeout=2).read()
                            except Exception:
                                pass

                    def _log_metrics(tag: str, t: dict, extra: str = ""):
                        print(
                            f"METRICS {tag}: status={t['status']} in={t.get('tokens_in')} out={t.get('tokens_out')} "
                            f"total={t['total_tokens']} reqs={t['request_count']} actions={t.get('completed_actions')} "
                            f"steps={t['step_count']} {extra}".strip(),
                            flush=True,
                        )

                    def live_hi():
                        prev = _current_task_ids(backend_port)
                        submit_ui("hi")
                        t = _wait_for_task_done(backend_port, prev, 20000)
                        _log_metrics("hi", t)
                        assert t["status"] == "completed"
                        assert t["step_count"] == 0, f"Expected 0 steps, got {t['step_count']}"
                        assert t["total_tokens"] < 600, f"Greeting used {t['total_tokens']} tokens!"
                        print("PASS: Live 1: Greeting", flush=True)

                    def live_contact_form():
                        page.goto(f"{base_url}/contact.html", wait_until="domcontentloaded")
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Fill first name as John, last name as Smith, email as john@example.com and country as India.")
                        t = _wait_for_task_done(backend_port, prev, 45000)
                        _log_metrics("contact", t)
                        assert t["status"] == "completed", f"Contact form failed: {t}"
                        assert page.locator("#fn").input_value() == "John"
                        assert page.locator("#ln").input_value() == "Smith"
                        assert page.locator("#em").input_value() == "john@example.com"
                        assert page.locator("#co").input_value() == "IN"
                        assert page.locator("#submittedBanner").inner_text() == ""
                        print("PASS: Live 5: Generic four-field form", flush=True)

                    def live_socivo_privacy():
                        page.goto("https://socivo.co.uk", wait_until="networkidle", timeout=25000)
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Open the privacy policy of this website.")
                        t = _wait_for_task_done(backend_port, prev, 50000)
                        page.wait_for_timeout(250)
                        actual_url = page.evaluate("() => location.href")
                        _log_metrics("socivo", t, f"url={actual_url}")
                        assert t["status"] == "completed", f"Socivo failed: {t}"
                        assert "privacy" in actual_url.lower() or any("privacy" in p.url.lower() for p in ctx.pages), f"Did not reach privacy policy: {actual_url}"
                        print("PASS: Live 2: Socivo privacy policy", flush=True)

                    def live_wiki_references():
                        page.goto("https://en.wikipedia.org/wiki/Artificial_intelligence", wait_until="domcontentloaded", timeout=25000)
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Take me to the References section.")
                        t = _wait_for_task_done(backend_port, prev, 50000)
                        page.wait_for_timeout(250)
                        actual_url = page.evaluate("() => location.href")
                        _log_metrics("wiki", t, f"url={actual_url}")
                        assert t["status"] == "completed", f"Wiki failed: {t}"
                        assert "references" in actual_url.lower() or page.evaluate("() => window.scrollY > 500"), f"Did not reach References: {actual_url}"
                        print("PASS: Live 3: Wikipedia References", flush=True)

                    def live_example_site():
                        page.goto("https://example.com", wait_until="domcontentloaded", timeout=20000)
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Click the Learn more link.")
                        t = _wait_for_task_done(backend_port, prev, 45000)
                        page.wait_for_timeout(250)
                        actual_url = page.evaluate("() => location.href")
                        _log_metrics("example", t, f"url={actual_url}")
                        assert t["status"] == "completed", f"Example.com failed: {t}"
                        assert "iana.org" in actual_url.lower() or any("iana.org" in p.url.lower() for p in ctx.pages), f"Did not follow link from example.com: {actual_url}"
                        print("PASS: Live 4: Example.com Learn more", flush=True)

                    def live_hidden_target():
                        page.goto(f"{base_url}/index.html", wait_until="domcontentloaded")
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Open the Privacy Policy page.")
                        t = _wait_for_task_done(backend_port, prev, 45000)
                        page.wait_for_timeout(250)
                        actual_url = page.evaluate("() => location.href")
                        _log_metrics("hidden", t, f"url={actual_url}")
                        assert t["status"] == "completed", f"Hidden target failed: {t}"
                        assert "privacy.html" in actual_url or any("privacy.html" in p.url for p in ctx.pages), f"Did not find Privacy Policy: {actual_url}"
                        print("PASS: Live 6: Hidden/omitted target discovery", flush=True)

                    def live_summarize():
                        page.goto(f"{base_url}/privacy.html", wait_until="domcontentloaded")
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Summarize this privacy policy page for me.")
                        t = _wait_for_task_done(backend_port, prev, 45000)
                        _log_metrics("summarize", t)
                        assert t["status"] == "completed", f"Summarize failed: {t}"
                        panel_txt = panel.inner_text("body").lower()
                        assert "personal data" in panel_txt or "privacy@example.test" in panel_txt or "not logged" in panel_txt or "never logged" in panel_txt, "Summary not grounded in page content!"
                        print("PASS: Live 7: Page summarization", flush=True)

                    def live_clarify():
                        page.goto(f"{base_url}/contact.html", wait_until="domcontentloaded")
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Fill my first name.")
                        # Wait for ASK_USER state
                        deadline = time.time() + 25.0
                        while time.time() < deadline:
                            with urllib.request.urlopen(f"http://127.0.0.1:{backend_port}/tasks", timeout=2) as r:
                                ts = [x for x in json.loads(r.read().decode()) if x["task_id"] not in prev]
                            if ts and ts[-1]["status"] == "waiting_for_input":
                                break
                            page.wait_for_timeout(300)
                        assert ts and ts[-1]["status"] == "waiting_for_input", f"Expected waiting_for_input, got {ts}"
                        submit_ui("Alice")
                        t = _wait_for_task_done(backend_port, prev, 35000)
                        _log_metrics("clarify", t)
                        assert t["status"] == "completed", f"Clarify failed: {t}"
                        assert page.locator("#fn").input_value() == "Alice", f"Expected Alice, got {page.locator('#fn').input_value()}"
                        print("PASS: Live 8: Clarification", flush=True)

                    def live_correct():
                        page.goto(f"{base_url}/contact.html", wait_until="domcontentloaded")
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Fill first name as John and country as India.")
                        # Wait until #fn is John or task completes, then correct or start follow-up
                        t = _wait_for_task_done(backend_port, prev, 40000)
                        assert page.locator("#co").input_value() == "IN"
                        prev2 = _current_task_ids(backend_port)
                        submit_ui("Actually, change the country to Japan.")
                        t2 = _wait_for_task_done(backend_port, prev2, 40000)
                        _log_metrics("correct", t2)
                        assert t2["status"] == "completed", f"Correction failed: {t2}"
                        assert page.locator("#co").input_value() == "JP", f"Expected JP, got {page.locator('#co').input_value()}"
                        assert page.locator("#fn").input_value() == "John", "Earlier field lost!"
                        print("PASS: Live 9: Live correction", flush=True)

                    def live_pause_resume():
                        page.goto(f"{base_url}/contact.html", wait_until="domcontentloaded")
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Fill first name as Bob and last name as Lee.")
                        pause_btn = panel.get_by_role("button", name="⏸ Pause")
                        pause_btn.wait_for(timeout=10000)
                        pause_btn.click()
                        page.wait_for_timeout(800)
                        snap_fn = page.locator("#fn").input_value()
                        snap_ln = page.locator("#ln").input_value()
                        page.wait_for_timeout(800)
                        assert page.locator("#fn").input_value() == snap_fn and page.locator("#ln").input_value() == snap_ln, "Action executed while paused!"
                        panel.get_by_role("button", name="▶ Resume").click()
                        t = _wait_for_task_done(backend_port, prev, 45000)
                        _log_metrics("pause", t)
                        assert t["status"] == "completed", f"Pause/resume failed: {t}"
                        assert page.locator("#fn").input_value() == "Bob"
                        assert page.locator("#ln").input_value() == "Lee"
                        print("PASS: Live 10: Pause/resume", flush=True)

                    def live_cancel():
                        page.goto(f"{base_url}/contact.html", wait_until="domcontentloaded")
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Fill first name as Eve, last name as Adams, email as eve@example.com and country as India.")
                        stop_btn = panel.get_by_role("button", name="⏹ Stop")
                        stop_btn.wait_for(timeout=10000)
                        stop_btn.click()
                        t = _wait_for_task_done(backend_port, prev, 15000)
                        _log_metrics("cancel", t)
                        assert t["status"] == "cancelled", f"Expected cancelled, got {t['status']}"
                        fn_now = page.locator("#fn").input_value()
                        page.wait_for_timeout(1000)
                        assert page.locator("#fn").input_value() == fn_now, "Stale action executed after cancel!"
                        print("PASS: Live 11: Cancellation", flush=True)

                    def live_approval():
                        page.goto(f"{base_url}/contact.html", wait_until="domcontentloaded")
                        page.locator("#fn").fill("Grace")
                        page.locator("#ln").fill("Hopper")
                        page.locator("#em").fill("grace@example.com")
                        page.locator("#co").select_option("US")
                        page.bring_to_front()
                        prev = _current_task_ids(backend_port)
                        submit_ui("Submit the enquiry form.")
                        panel.get_by_role("button", name="✓ Approve").wait_for(timeout=25000)
                        assert page.locator("#submittedBanner").inner_text() == "", "Submitted before approval!"
                        panel.get_by_role("button", name="✗ Reject").click()
                        page.wait_for_timeout(1000)
                        assert page.locator("#submittedBanner").inner_text() == "", "Submitted after rejection!"
                        # Cancel/finish rejected task cleanly, then test Approve
                        try:
                            with urllib.request.urlopen(f"http://127.0.0.1:{backend_port}/tasks", timeout=2) as r:
                                for x in json.loads(r.read().decode()):
                                    if x["status"] not in ("completed", "failed", "cancelled"):
                                        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{backend_port}/tasks/{x['task_id']}/cancel", method="POST"), timeout=2).read()
                        except Exception:
                            pass
                        prev2 = _current_task_ids(backend_port)
                        submit_ui("Submit the enquiry form.")
                        panel.get_by_role("button", name="✓ Approve").wait_for(timeout=45000)
                        panel.get_by_role("button", name="✓ Approve").click()
                        t = _wait_for_task_done(backend_port, prev2, 75000)
                        _log_metrics("approval", t)
                        assert t["status"] == "completed", f"Approval failed: {t}"
                        assert page.locator("#submittedBanner").inner_text() == "SUBMITTED:Grace"
                        print("PASS: Live 12: Approval/rejection", flush=True)

                    tests = [
                        ("hi", "Live 1: Greeting", live_hi),
                        ("socivo", "Live 2: Socivo privacy policy", live_socivo_privacy),
                        ("wiki", "Live 3: Wikipedia References", live_wiki_references),
                        ("example", "Live 4: Example.com Learn more", live_example_site),
                        ("contact", "Live 5: Generic four-field form", live_contact_form),
                        ("hidden", "Live 6: Hidden/omitted target", live_hidden_target),
                        ("summarize", "Live 7: Page summarization", live_summarize),
                        ("clarify", "Live 8: Clarification", live_clarify),
                        ("correct", "Live 9: Live correction", live_correct),
                        ("pause", "Live 10: Pause/resume", live_pause_resume),
                        ("cancel", "Live 11: Cancellation", live_cancel),
                        ("approval", "Live 12: Approval/rejection", live_approval),
                    ]
                    selected = [(k, n, f) for (k, n, f) in tests if not only or k in only]
                    for idx, (key, name, fn) in enumerate(selected):
                        if idx > 0 and (not provider or provider == "groq") and key != "hi":
                            print("[Live E2E] Pacing 25s for Groq 7K ITPM...", flush=True)
                            page.wait_for_timeout(25000)
                        t0 = time.time()
                        live_check(name, fn)
                        print(f"[Live E2E] {key} elapsed={time.time() - t0:.1f}s", flush=True)
                finally:
                    ctx.close()
        finally:
            proc.terminate()
            proc.wait(timeout=5)
            backend_log.close()
            server.shutdown()
            server.server_close()

    print(f"\nLIVE E2E RESULT: {passed} passed, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--provider", choices=["groq", "gemini"], default=None)
    parser.add_argument("--only", default=None, help="Comma-separated live test keys: hi,contact,socivo,wiki,example")
    args = parser.parse_args()
    if args.mode == "offline":
        raise SystemExit(run_offline_suite(skip_build=args.skip_build))
    only_set = {x.strip() for x in args.only.split(",") if x.strip()} if args.only else None
    raise SystemExit(run_live_suite(skip_build=args.skip_build, provider=args.provider, only=only_set))
