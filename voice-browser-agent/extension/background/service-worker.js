/**
 * Background service worker for the Voice Browser Agent extension.
 *
 * Responsibilities:
 * - Open the side panel when the extension action is clicked.
 * - Relay messages between the side panel and content scripts.
 * - Maintain a WebSocket connection to the FastAPI backend.
 * - Broadcast backend events to the side panel.
 * - Manage active-tab identity for the current task.
 *
 * Adapted from kiki-group/kiki-oss (MIT) commit bfb415f.
 * Original: extension/background/service-worker.js
 * Changes: removed direct LLM calls, Deepgram/offscreen audio, Kiki state
 * machine; replaced with backend WebSocket bridge and side panel integration.
 *
 * Content script injection:
 *   Chrome only auto-injects declarative content scripts into pages that load
 *   AFTER the extension is installed or reloaded. The helpers pingContentScript
 *   and ensureContentScriptInjected detect missing scripts and inject on demand
 *   using chrome.scripting.executeScript (already in permissions), guarded by
 *   window.__vbaInitialized for idempotency.
 *
 * WebSocket reconnection:
 *   - GET_CONNECTION_STATUS lets a newly-mounted side panel read the live WS
 *     state without waiting for a future CONNECTION_STATUS broadcast. This fixes
 *     the "stuck on disconnected after close-reopen" bug.
 *   - Liveness detection: each heartbeat records _lastPingSentMs. The next
 *     heartbeat checks whether a PONG arrived in time; if not it force-closes
 *     the stale socket to trigger clean reconnection.
 *   - connectBackend guards against CLOSING state in addition to OPEN/CONNECTING
 *     so a mid-close socket does not block a fresh connection attempt.
 *   - Exponential back-off (capped at 30 s) for repeated failures.
 */

'use strict';

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

/** Backend WebSocket URL — read from storage or use hosted Render backend. */
const DEFAULT_BACKEND_WS = 'wss://extension-u1zs.onrender.com/ws';

/** Heartbeat interval in ms. Keep below Chrome's 30-second idle limit. */
const HEARTBEAT_INTERVAL_MS = 20_000;

/**
 * Max time to wait for a PONG after a PING before treating the socket as dead.
 * Must be less than HEARTBEAT_INTERVAL_MS.
 */
const PONG_TIMEOUT_MS = 8_000;

/** Reconnect back-off: start, cap (ms). */
const RECONNECT_MIN_MS = 2_000;
const RECONNECT_MAX_MS = 30_000;

/** Ordered list of content scripts, matching manifest.json declaration. */
const CONTENT_SCRIPT_FILES = [
  'content/observation-engine.js',
  'content/action-executors.js',
  'content/action-dispatch.js',
  'content/content-bridge.js',
];

/** Schemes where content scripts can be injected. */
const INJECTABLE_SCHEMES = ['http:', 'https:'];

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

/** Active WebSocket connection to the FastAPI backend. */
let _ws = null;

/** Timer handle for the WebSocket heartbeat. */
let _heartbeatTimer = null;

/** ID of the browser tab currently associated with the active task. */
let _activeTabId = null;

/** Whether a reconnect is already scheduled/in-progress. */
let _reconnecting = false;

/** Consecutive failed connection attempts (for back-off). */
let _failCount = 0;

/** Timestamp of the last PING sent over the WebSocket (ms). */
let _lastPingSentMs = 0;

/** Timestamp of the last PONG received over the WebSocket (ms). */
let _lastPongReceivedMs = 0;

// ---------------------------------------------------------------------------
// Content script availability
// ---------------------------------------------------------------------------

/** Returns true only for http:// and https:// URLs. */
function isInjectableUrl(url) {
  if (!url) return false;
  try {
    return INJECTABLE_SCHEMES.includes(new URL(url).protocol);
  } catch {
    return false;
  }
}

/**
 * Pings the content script on a tab.
 * Resolves true if the bridge responds within 800 ms, false otherwise.
 *
 * @param {number} tabId
 * @returns {Promise<boolean>}
 */
function pingContentScript(tabId) {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(false), 800);
    chrome.tabs.sendMessage(tabId, { type: 'PING' }, (resp) => {
      clearTimeout(timer);
      resolve(!chrome.runtime.lastError && resp?.ok === true);
    });
  });
}

/**
 * Ensures the content scripts are running on a tab.
 *
 * 1. PING — fast-path if already present.
 * 2. chrome.scripting.executeScript with all 4 files in order.
 * 3. PING again to verify.
 *
 * window.__vbaInitialized guard makes repeated injection idempotent.
 * Requires 'scripting' permission (declared) and activeTab or matching host.
 *
 * @param {number} tabId
 * @param {string} [tabUrl]
 * @returns {Promise<{ok: boolean, error?: string}>}
 */
async function ensureContentScriptInjected(tabId, tabUrl) {
  if (!isInjectableUrl(tabUrl)) {
    const msg = `Tab is not injectable (${tabUrl || 'unknown URL'}). ` +
                'Navigate to an http:// or https:// page and try again.';
    console.warn('[VBA SW] injection skipped —', msg);
    return { ok: false, error: msg };
  }

  if (await pingContentScript(tabId)) {
    console.debug('[VBA SW] content script already present on tab', tabId);
    return { ok: true };
  }

  console.log('[VBA SW] content script missing on tab', tabId, '— injecting…');
  try {
    await chrome.scripting.executeScript({
      target: { tabId },
      files: CONTENT_SCRIPT_FILES,
    });
    console.log('[VBA SW] injection complete on tab', tabId);
  } catch (err) {
    const msg = `Script injection failed: ${err.message}`;
    console.error('[VBA SW]', msg);
    return { ok: false, error: msg };
  }

  if (!(await pingContentScript(tabId))) {
    const msg = 'Injection appeared to succeed but content bridge did not respond to PING.';
    console.error('[VBA SW]', msg, 'tab', tabId);
    return { ok: false, error: msg };
  }

  console.log('[VBA SW] content script confirmed on tab', tabId);
  return { ok: true };
}

// ---------------------------------------------------------------------------
// Side panel: open on toolbar icon click
// ---------------------------------------------------------------------------

chrome.action.onClicked.addListener(async (tab) => {
  chrome.sidePanel.open({ tabId: tab.id }).catch((err) => {
    console.error('[VBA] Failed to open side panel:', err);
  });

  _activeTabId = tab.id;

  // Proactively inject content scripts while activeTab permission is active.
  if (isInjectableUrl(tab.url)) {
    await ensureContentScriptInjected(tab.id, tab.url);
  }
});

// ---------------------------------------------------------------------------
// WebSocket — connection
// ---------------------------------------------------------------------------

async function getBackendWsUrl() {
  try {
    const data = await chrome.storage.local.get('backendWsUrl');
    return data.backendWsUrl || DEFAULT_BACKEND_WS;
  } catch {
    return DEFAULT_BACKEND_WS;
  }
}

/**
 * Connects to the FastAPI WebSocket endpoint.
 *
 * Guards:
 *   - Skips if the socket is already OPEN or CONNECTING.
 *   - Skips if another connect attempt is in flight (_reconnecting).
 *   - Treats CLOSING sockets the same as absent (a close event will fire soon,
 *     but we don't wait for it; the new socket races it safely).
 */
async function connectBackend() {
  if (_ws) {
    const rs = _ws.readyState;
    // 0=CONNECTING 1=OPEN — both mean a live attempt is underway.
    if (rs === WebSocket.OPEN || rs === WebSocket.CONNECTING) return;
    // 2=CLOSING — close event will fire; don't create a second socket.
    if (rs === WebSocket.CLOSING) return;
    // 3=CLOSED — fall through to create a new socket.
  }
  if (_reconnecting) return;
  _reconnecting = true;

  const url = await getBackendWsUrl();
  console.log('[VBA] Connecting to backend:', url);
  broadcastToSidePanel({
    type: 'CONNECTION_STATUS',
    connected: false,
    connectionState: _failCount >= 1 ? 'waking' : 'connecting',
  });

  try {
    _ws = new WebSocket(url);
  } catch (err) {
    console.error('[VBA] WebSocket construction failed:', err);
    _reconnecting = false;
    scheduleReconnect();
    return;
  }

  _ws.addEventListener('open', async () => {
    console.log('[VBA] Backend connected.');
    _reconnecting = false;
    _failCount = 0;
    _lastPingSentMs = 0;
    _lastPongReceivedMs = 0;
    try {
      const stored = await chrome.storage.local.get('vba_supabase_session');
      const token = stored?.vba_supabase_session?.access_token;
      if (token) {
        sendToBackend({ type: 'AUTH', token });
      }
    } catch {
      // Ignore storage read errors
    }
    broadcastToSidePanel({ type: 'CONNECTION_STATUS', connected: true, connectionState: 'connected' });
    startHeartbeat();
  });

  _ws.addEventListener('message', (event) => {
    try {
      const msg = JSON.parse(event.data);

      // Track PONG for liveness detection.
      if (msg.type === 'PONG') {
        _lastPongReceivedMs = Date.now();
        // Do not forward PONG to the side panel — it is a transport-level ack.
        return;
      }

      // Phase 3: intercept agent-loop messages before forwarding to side panel.
      handleAgentMessage(msg);

      broadcastToSidePanel(msg);
    } catch {
      console.warn('[VBA] Received non-JSON message from backend:', event.data);
    }
  });

  _ws.addEventListener('close', (event) => {
    console.warn('[VBA] Backend disconnected. Code:', event.code);
    stopHeartbeat();
    broadcastToSidePanel({
      type: 'CONNECTION_STATUS',
      connected: false,
      connectionState: event.code === 4401 ? 'auth_required' : 'disconnected',
    });
    _reconnecting = false;
    _failCount++;
    if (event.code !== 4401 && event.code !== 4403) {
      scheduleReconnect();
    }
  });

  _ws.addEventListener('error', () => {
    // 'close' fires after 'error'; reconnect is handled there.
    console.error('[VBA] WebSocket error (close will follow).');
  });
}

function sendToBackend(msg) {
  if (!_ws || _ws.readyState !== WebSocket.OPEN) {
    console.warn('[VBA] Cannot send — backend not connected.');
    return false;
  }
  _ws.send(JSON.stringify(msg));
  return true;
}

// ---------------------------------------------------------------------------
// Heartbeat with liveness detection
// ---------------------------------------------------------------------------

function startHeartbeat() {
  stopHeartbeat();
  _heartbeatTimer = setInterval(() => {
    if (!_ws || _ws.readyState !== WebSocket.OPEN) return;

    // Liveness check: if we sent a PING and no PONG arrived within PONG_TIMEOUT_MS,
    // the connection is stale. Force-close to trigger a clean reconnect.
    if (
      _lastPingSentMs > 0 &&
      Date.now() - _lastPingSentMs > PONG_TIMEOUT_MS &&
      _lastPongReceivedMs < _lastPingSentMs
    ) {
      console.warn('[VBA] PONG not received — connection stale. Forcing reconnect.');
      _ws.close(4000, 'pong-timeout');
      return; // close event will trigger scheduleReconnect
    }

    _lastPingSentMs = Date.now();
    _ws.send(JSON.stringify({ type: 'PING' }));
  }, HEARTBEAT_INTERVAL_MS);
}

function stopHeartbeat() {
  if (_heartbeatTimer) {
    clearInterval(_heartbeatTimer);
    _heartbeatTimer = null;
  }
}

// ---------------------------------------------------------------------------
// Reconnect with exponential back-off
// ---------------------------------------------------------------------------

/**
 * Schedules a reconnect attempt.
 * Delay grows exponentially with each failure, capped at RECONNECT_MAX_MS.
 */
function scheduleReconnect() {
  if (_reconnecting) return;
  _reconnecting = true;

  const delay = Math.min(
    RECONNECT_MIN_MS * Math.pow(1.5, Math.min(_failCount, 10)),
    RECONNECT_MAX_MS,
  );

  console.log('[VBA] Reconnect in', Math.round(delay / 1000), 's (attempt', _failCount + 1, ')');

  setTimeout(() => {
    _reconnecting = false;
    connectBackend();
  }, delay);
}

// ---------------------------------------------------------------------------
// Message relay
// ---------------------------------------------------------------------------

function broadcastToSidePanel(msg) {
  chrome.runtime.sendMessage(msg).catch(() => {});
}

/** Sends a message to a content script; surfaces errors explicitly. */
function sendToContentScript(tabId, msg, cb) {
  console.debug('[VBA SW] → content script tab', tabId, 'type:', msg.type);
  chrome.tabs.sendMessage(tabId, msg, (result) => {
    if (chrome.runtime.lastError) {
      const errMsg = chrome.runtime.lastError.message;
      console.error('[VBA SW] content script error tab', tabId, ':', errMsg);
      cb({ ok: false, error: errMsg });
      return;
    }
    console.debug('[VBA SW] ← content script tab', tabId, 'ok:', result?.ok);
    cb(result);
  });
}

function resolveDiagTabId(msg) {
  return _activeTabId || msg.tabId || null;
}

function getTabUrl(tabId) {
  return new Promise((resolve) => {
    chrome.tabs.get(tabId, (tab) => {
      if (chrome.runtime.lastError) { resolve(undefined); return; }
      resolve(tab?.url);
    });
  });
}

// ---------------------------------------------------------------------------
// Message listener
// ---------------------------------------------------------------------------

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || !msg.type) return false;

  console.debug('[VBA SW] received:', msg.type);

  switch (msg.type) {

    // ── Core Phase 1 messages ─────────────────────────────────────────────────

    case 'SUBMIT_COMMAND': {
      if (msg.tabId) _activeTabId = msg.tabId;
      const sent = sendToBackend({
        type: 'SUBMIT_COMMAND',
        command: msg.command,
        tabId: _activeTabId,
        url: msg.url,
        title: msg.title,
        conversation_id: msg.conversationId || null,
      });
      sendResponse({ ok: sent });
      return false;
    }

    case 'GET_ACTIVE_TAB': {
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        const tab = tabs[0] || null;
        sendResponse({ tab: tab ? { id: tab.id, url: tab.url, title: tab.title } : null });
      });
      return true;
    }

    case 'SET_ACTIVE_TAB': {
      _activeTabId = msg.tabId;
      sendResponse({ ok: true });
      return false;
    }

    case 'PING':
      sendResponse({ ok: true });
      return false;

    // ── Fix: synchronous connection-state query ────────────────────────────────
    //
    // The side panel calls this on every mount to get the current WS state.
    // Without this, a panel that mounts while the WS is already OPEN never
    // receives the CONNECTION_STATUS:true broadcast (which fired before mount)
    // and stays stuck on "Backend disconnected — retrying…".
    case 'GET_CONNECTION_STATUS': {
      sendResponse({
        connected: _ws !== null && _ws.readyState === WebSocket.OPEN,
      });
      return false;
    }

    // ── Phase 2: Diagnostic observation ───────────────────────────────────────
    case 'DIAG_OBSERVE': {
      const tabId = resolveDiagTabId(msg);
      console.log('[VBA SW] DIAG_OBSERVE — tabId:', tabId);

      if (!tabId) {
        sendResponse({
          ok: false,
          error: 'No tab identified. Click the VBA toolbar icon on a webpage first.',
        });
        return false;
      }

      (async () => {
        const tabUrl = await getTabUrl(tabId);
        const inject = await ensureContentScriptInjected(tabId, tabUrl);
        if (!inject.ok) { sendResponse({ ok: false, error: inject.error }); return; }

        sendToContentScript(tabId, { type: 'OBSERVE' }, (result) => {
          sendResponse(result);
          if (result?.ok) {
            sendToBackend({
              type: 'OBSERVATION_RESPONSE',
              tabId,
              observationId: result.observationId,
              compact: result.compact,
            });
          }
        });
      })();
      return true;
    }

    // ── Phase 2: Diagnostic action execution ──────────────────────────────────
    case 'DIAG_EXECUTE': {
      const diagTabId = resolveDiagTabId(msg);
      console.log('[VBA SW] DIAG_EXECUTE — tabId:', diagTabId, 'action:', msg.action?.action);

      if (!diagTabId) {
        sendResponse({
          ok: false,
          error: 'No tab identified. Click the VBA toolbar icon on a webpage first.',
        });
        return false;
      }

      (async () => {
        const tabUrl = await getTabUrl(diagTabId);
        const inject = await ensureContentScriptInjected(diagTabId, tabUrl);
        if (!inject.ok) { sendResponse({ ok: false, error: inject.error }); return; }

        sendToContentScript(
          diagTabId,
          { type: 'EXECUTE_ACTION', action: msg.action },
          (result) => {
            sendResponse(result);
            sendToBackend({ type: 'ACTION_RESPONSE', tabId: diagTabId, result });
          }
        );
      })();
      return true;
    }

    case 'AUTH_TOKEN_UPDATED': {
      if (_ws && _ws.readyState === WebSocket.OPEN && msg.token) {
        sendToBackend({ type: 'AUTH_REFRESH', token: msg.token });
      } else if (!_ws || _ws.readyState === WebSocket.CLOSED) {
        connectBackend();
      }
      sendResponse({ ok: true });
      return false;
    }

    case 'AUTH_SESSION_CLEARED': {
      if (_ws) {
        try { _ws.close(1000, 'user-signed-out'); } catch {}
      }
      sendResponse({ ok: true });
      return false;
    }

    default:
      return false;
  }
});

// ---------------------------------------------------------------------------
// Phase 3: Backend WebSocket message → content script relay
//
// The backend agent sends AGENT_OBSERVE and AGENT_EXECUTE over WebSocket.
// service-worker.js receives them in the _ws.addEventListener('message')
// handler (which calls broadcastToSidePanel, then chrome.runtime.sendMessage).
// The message listener above only handles messages FROM extension pages.
//
// Instead, we intercept them in the WebSocket message handler directly.
// We patch the existing handler by wrapping broadcastToSidePanel to also
// check for agent messages.
// ---------------------------------------------------------------------------

/**
 * Wait for a tab to finish loading after navigation (capped at timeoutMs).
 * Adapted from nanobrowser/nanobrowser (Apache-2.0) evidence.ts NAVIGATION_READY_MS.
 */
function waitForTabLoad(tabId, timeoutMs = 5000) {
  return new Promise((resolve) => {
    let finished = false;
    let sawLoading = false;
    let graceTimer = null;
    const finish = () => {
      if (finished) return;
      finished = true;
      chrome.tabs.onUpdated.removeListener(onUpdated);
      clearTimeout(timer);
      if (graceTimer) clearTimeout(graceTimer);
      resolve();
    };
    const onUpdated = (updatedTabId, changeInfo) => {
      if (updatedTabId !== tabId) return;
      if (changeInfo.status === 'loading') {
        sawLoading = true;
        if (graceTimer) { clearTimeout(graceTimer); graceTimer = null; }
      } else if (changeInfo.status === 'complete') {
        finish();
      }
    };
    chrome.tabs.onUpdated.addListener(onUpdated);
    const timer = setTimeout(finish, timeoutMs);
    chrome.tabs.get(tabId, (tab) => {
      if (chrome.runtime.lastError || !tab) { finish(); return; }
      if (tab.status === 'complete' && !sawLoading) {
        // Grace period for SPA soft-navigation or delayed redirect before resolving
        graceTimer = setTimeout(() => { if (!finished && !sawLoading) finish(); }, 700);
      }
    });
  });
}

/** Handle agent-loop messages broadcast from the WebSocket. */
function handleAgentMessage(msg) {
  if (!msg || !msg.type) return;

  if (msg.type === 'AGENT_OBSERVE') {
    const agentTabId = msg.tab_id || _activeTabId;
    console.log('[VBA SW] AGENT_OBSERVE — tabId:', agentTabId, 'task:', msg.task_id);
    if (!agentTabId) {
      sendToBackend({
        type: 'OBSERVATION_RESPONSE',
        task_id: msg.task_id,
        task_version: msg.task_version,
        ok: false,
        error: 'No tab ID. Click the VBA toolbar icon on a webpage first.',
      });
      return;
    }
    (async () => {
      const tabUrl = await getTabUrl(agentTabId);
      const inject = await ensureContentScriptInjected(agentTabId, tabUrl);
      if (!inject.ok) {
        sendToBackend({
          type: 'OBSERVATION_RESPONSE',
          task_id: msg.task_id,
          task_version: msg.task_version,
          ok: false,
          error: inject.error,
        });
        return;
      }
      sendToContentScript(agentTabId, { type: 'OBSERVE' }, (result) => {
        if (result?.ok) {
          sendToBackend({
            type: 'OBSERVATION_RESPONSE',
            task_id: msg.task_id,
            task_version: msg.task_version,
            tabId: agentTabId,
            observationId: result.observationId,
            compact: result.compact,
            structured: result.structured,
            ok: true,
          });
        } else {
          sendToBackend({
            type: 'OBSERVATION_RESPONSE',
            task_id: msg.task_id,
            task_version: msg.task_version,
            ok: false,
            error: result?.error || 'Observation failed.',
          });
        }
      });
    })();
    return;
  }

  if (msg.type === 'AGENT_EXECUTE') {
    const execTabId = msg.tab_id || _activeTabId;
    console.log('[VBA SW] AGENT_EXECUTE — tabId:', execTabId, 'action:', msg.action?.action, 'task:', msg.task_id);
    if (!execTabId) {
      sendToBackend({
        type: 'ACTION_RESPONSE',
        task_id: msg.task_id,
        task_version: msg.task_version,
        result: { status: 'failed', error: 'No tab ID.', action: msg.action?.action },
      });
      return;
    }
    (async () => {
      const tabUrl = await getTabUrl(execTabId);
      const inject = await ensureContentScriptInjected(execTabId, tabUrl);
      if (!inject.ok) {
        sendToBackend({
          type: 'ACTION_RESPONSE',
          task_id: msg.task_id,
          task_version: msg.task_version,
          result: { status: 'failed', error: inject.error, action: msg.action?.action },
        });
        return;
      }
      // Track any new tab opened by this action (e.g. target="_blank" links).
      let createdTabId = null;
      const onTabCreated = (newTab) => {
        if (newTab.openerTabId === execTabId && createdTabId === null) {
          createdTabId = newTab.id;
        }
      };
      chrome.tabs.onCreated.addListener(onTabCreated);

      sendToContentScript(
        execTabId,
        { type: 'EXECUTE_ACTION', action: msg.action },
        async (result) => {
          // Give Chrome a brief tick to fire tabs.onCreated for target="_blank" clicks.
          await new Promise((r) => setTimeout(r, 120));
          chrome.tabs.onCreated.removeListener(onTabCreated);

          let targetTabId = execTabId;
          if (createdTabId === null && result?.result?.openNewTabUrl) {
            try {
              const newTab = await chrome.tabs.create({ url: result.result.openNewTabUrl, active: true });
              if (newTab?.id != null) {
                createdTabId = newTab.id;
              }
            } catch (e) {
              console.warn('[VBA SW] Fallback tabs.create failed:', e?.message || e);
            }
          }
          if (createdTabId !== null) {
            targetTabId = createdTabId;
            _activeTabId = createdTabId;
            if (!result) result = { status: 'executed', result: { navigating: true } };
            result.newTabId = createdTabId;
          }

          if (result?.result?.navigating || createdTabId !== null) {
            await waitForTabLoad(targetTabId, 5000);
            const newUrl = await getTabUrl(targetTabId);
            const reInject = await ensureContentScriptInjected(targetTabId, newUrl);
            if (reInject.ok) {
              await new Promise((res) => {
                sendToContentScript(targetTabId, { type: 'OBSERVE' }, (obsRes) => {
                  if (obsRes?.ok) {
                    result.observation = {
                      observationId: obsRes.observationId,
                      compact: obsRes.compact,
                      structured: obsRes.structured,
                    };
                  }
                  res();
                });
              });
            }
          }
          sendToBackend({
            type: 'ACTION_RESPONSE',
            task_id: msg.task_id,
            task_version: msg.task_version,
            result: result || { status: 'failed', error: 'No result.', action: msg.action?.action },
          });
        }
      );
    })();
  }
}

// ---------------------------------------------------------------------------
// Service worker lifecycle
// ---------------------------------------------------------------------------

chrome.runtime.onInstalled.addListener(async () => {
  console.log('[VBA] Extension installed.');
  try {
    const data = await chrome.storage.local.get('backendWsUrl');
    if (
      data?.backendWsUrl === 'ws://127.0.0.1:8000/ws' ||
      data?.backendWsUrl === 'ws://localhost:8000/ws'
    ) {
      await chrome.storage.local.remove('backendWsUrl');
    }
  } catch {
    // Ignore storage cleanup errors
  }
  connectBackend();
});

chrome.runtime.onStartup.addListener(() => {
  console.log('[VBA] Browser started.');
  connectBackend();
});

// Connect when the service worker first loads (covers dev reloads).
connectBackend();

// Reconnect immediately if backendWsUrl is updated in chrome.storage.local.
chrome.storage.onChanged.addListener((changes, areaName) => {
  if (areaName === 'local' && changes.backendWsUrl) {
    console.log('[VBA] backendWsUrl changed — reconnecting…');
    if (_ws) {
      try { _ws.close(1000, 'backend-url-changed'); } catch {}
    } else {
      connectBackend();
    }
  }
});
