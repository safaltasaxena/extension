/**
 * Diagnostic panel component for inspecting observations and testing actions.
 *
 * Development-only tool — does not replace the natural-language command
 * interface. Allows manually triggering observations and executing validated
 * test actions through the Chrome extension message bridge.
 *
 * Fix history:
 *   - Use callback-based sendMessage to avoid MV3 Promise-hanging bug.
 *   - Query the active tab directly so DIAG_OBSERVE always has a tabId.
 *   - Send action.action (not action.type) to match dispatcher contract.
 *   - Add 10-second timeout so failures are never silent.
 *   - Render errors visibly; show loading/success/timeout states.
 */
import React, { useState, useCallback, useEffect } from 'react';

/** Available action types matching the Phase 2 action contract. */
const ACTION_TYPES = [
  'observe', 'click', 'fill', 'select', 'check', 'uncheck',
  'scroll', 'press_key', 'navigate', 'switch_tab', 'wait_for_state', 'extract',
];

/** Timeout in ms for any single message round-trip. */
const MSG_TIMEOUT_MS = 10_000;

/**
 * Wrapper around chrome.runtime.sendMessage that:
 *   - Uses the callback form (not Promise) to avoid MV3 service-worker
 *     idle-drop silently hanging Promises.
 *   - Rejects after MSG_TIMEOUT_MS with a human-readable timeout message.
 *   - Rejects immediately on chrome.runtime.lastError.
 *
 * @param {object} msg - Message to send.
 * @returns {Promise<any>} Resolves with the response or rejects on error/timeout.
 */
function sendMessage(msg) {
  return new Promise((resolve, reject) => {
    let done = false;

    const timer = setTimeout(() => {
      if (done) return;
      done = true;
      console.warn('[VBA Diag] sendMessage timeout for', msg.type);
      reject(new Error(
        `Timed out after ${MSG_TIMEOUT_MS / 1000}s waiting for ${msg.type} response. ` +
        'Make sure the extension is loaded on an http/https page (not chrome:// or new tab).'
      ));
    }, MSG_TIMEOUT_MS);

    try {
      chrome.runtime.sendMessage(msg, (response) => {
        if (done) return;
        done = true;
        clearTimeout(timer);

        if (chrome.runtime.lastError) {
          const errMsg = chrome.runtime.lastError.message || 'Unknown runtime error';
          console.error('[VBA Diag] runtime error for', msg.type, ':', errMsg);
          reject(new Error(errMsg));
          return;
        }

        console.debug('[VBA Diag] response for', msg.type, ':', response);
        resolve(response);
      });
    } catch (syncErr) {
      done = true;
      clearTimeout(timer);
      reject(syncErr);
    }
  });
}

export function DiagnosticPanel() {
  const [observation, setObservation] = useState(null);
  const [actionResult, setActionResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [loadingWhat, setLoadingWhat] = useState('');
  const [error, setError] = useState(null);
  const [activeTabId, setActiveTabId] = useState(null);

  // Action form state.
  const [actionType, setActionType] = useState('click');
  const [ref, setRef] = useState('');
  const [paramKey, setParamKey] = useState('');
  const [paramValue, setParamValue] = useState('');

  // ---------------------------------------------------------------------------
  // Resolve the active tab ID on mount and whenever the user focuses a tab.
  // We need this so DIAG_OBSERVE always sends the correct tabId.
  // ---------------------------------------------------------------------------
  useEffect(() => {
    function fetchActiveTab() {
      // GET_ACTIVE_TAB is an existing service worker handler.
      sendMessage({ type: 'GET_ACTIVE_TAB' })
        .then((resp) => {
          if (resp?.tab?.id) {
            setActiveTabId(resp.tab.id);
            console.debug('[VBA Diag] active tab resolved:', resp.tab.id, resp.tab.url);
          } else {
            console.warn('[VBA Diag] GET_ACTIVE_TAB returned no tab');
          }
        })
        .catch((err) => console.warn('[VBA Diag] GET_ACTIVE_TAB failed:', err.message));
    }

    fetchActiveTab();

    // Refresh when tabs are activated.
    if (chrome.tabs?.onActivated) {
      chrome.tabs.onActivated.addListener(fetchActiveTab);
      return () => chrome.tabs.onActivated.removeListener(fetchActiveTab);
    }
  }, []);

  // ---------------------------------------------------------------------------
  // Request a page observation from the active tab.
  // ---------------------------------------------------------------------------
  const requestObservation = useCallback(async () => {
    console.log('[VBA Diag] requestObservation — activeTabId:', activeTabId);
    setLoading(true);
    setLoadingWhat('Observing page…');
    setError(null);

    try {
      const response = await sendMessage({
        type: 'DIAG_OBSERVE',
        // Send explicit tabId — the service worker uses _activeTabId || msg.tabId.
        // If _activeTabId is not set yet (no command submitted), msg.tabId is the fallback.
        tabId: activeTabId,
      });

      console.log('[VBA Diag] DIAG_OBSERVE response:', response);

      if (response?.ok) {
        setObservation(response);
      } else {
        setError(response?.error || 'Observation returned ok=false with no error message.');
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      setLoadingWhat('');
    }
  }, [activeTabId]);

  // ---------------------------------------------------------------------------
  // Execute a validated action on the active tab.
  // ---------------------------------------------------------------------------
  const executeAction = useCallback(async () => {
    console.log('[VBA Diag] executeAction — type:', actionType, 'ref:', ref, 'tabId:', activeTabId);
    setLoading(true);
    setLoadingWhat(`Executing ${actionType}…`);
    setError(null);
    setActionResult(null);

    try {
      // IMPORTANT: the action object must use the key "action" (not "type")
      // because action-dispatch.js reads action.action to identify the action type.
      const action = {
        action: actionType,                             // ← correct key for dispatcher
        ref: ref ? parseInt(ref, 10) : undefined,
        observationId: observation?.observationId ?? undefined,
        params: {},
      };

      // Add params if provided.
      if (paramKey && paramValue) {
        action.params[paramKey] = paramValue;
      }

      const response = await sendMessage({
        type: 'DIAG_EXECUTE',
        action,
        tabId: activeTabId,
      });

      console.log('[VBA Diag] DIAG_EXECUTE response:', response);

      if (response) {
        setActionResult(response);
      } else {
        setError('No response received from service worker.');
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      setLoadingWhat('');
    }
  }, [actionType, ref, paramKey, paramValue, observation, activeTabId]);

  // ---------------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------------
  return (
    <div style={styles.container}>
      <div style={styles.header}>
        <span style={styles.headerTitle}>🔧 Diagnostic Panel</span>
        <span style={styles.badge}>DEV</span>
        {activeTabId
          ? <span style={styles.tabBadge}>Tab {activeTabId}</span>
          : <span style={styles.tabBadgeWarn}>⚠ No tab</span>
        }
      </div>

      {/* Persistent error box — always visible when non-null */}
      {error && (
        <div style={styles.errorBox}>
          <strong>❌ Error:</strong> {error}
        </div>
      )}

      {/* Loading indicator */}
      {loading && (
        <div style={styles.loadingBox}>
          ⏳ {loadingWhat}
        </div>
      )}

      {/* Observation controls */}
      <div style={styles.section}>
        <button
          onClick={requestObservation}
          disabled={loading}
          style={loading ? styles.btnDisabled : styles.btn}
        >
          👁️ Observe Page
        </button>

        {observation && !loading && (
          <div style={styles.resultBox}>
            <div style={styles.resultHeader}>
              ✅ Observation #{observation.observationId}
            </div>
            <pre style={styles.pre}>{observation.compact}</pre>
            <details>
              <summary style={styles.detailsSummary}>
                Structured ({Object.keys(observation.structured || {}).length} sections)
              </summary>
              <pre style={styles.pre}>
                {JSON.stringify(observation.structured, null, 2)}
              </pre>
            </details>
          </div>
        )}
      </div>

      {/* Action controls */}
      <div style={styles.section}>
        <div style={styles.sectionTitle}>Execute Action</div>

        <label style={styles.label}>
          Action Type
          <select
            value={actionType}
            onChange={(e) => setActionType(e.target.value)}
            style={styles.input}
          >
            {ACTION_TYPES.map((t) => (
              <option key={t} value={t}>{t}</option>
            ))}
          </select>
        </label>

        <label style={styles.label}>
          Element Ref (from observation)
          <input
            type="number"
            value={ref}
            onChange={(e) => setRef(e.target.value)}
            placeholder="e.g. 3"
            style={styles.input}
          />
        </label>

        <label style={styles.label}>
          Param Key
          <input
            type="text"
            value={paramKey}
            onChange={(e) => setParamKey(e.target.value)}
            placeholder="e.g. value, url, key"
            style={styles.input}
          />
        </label>

        <label style={styles.label}>
          Param Value
          <input
            type="text"
            value={paramValue}
            onChange={(e) => setParamValue(e.target.value)}
            placeholder="e.g. Hello, https://..., Enter"
            style={styles.input}
          />
        </label>

        <button
          onClick={executeAction}
          disabled={loading}
          style={loading ? styles.btnDisabled : styles.btn}
        >
          ▶️ Execute
        </button>

        {actionResult && !loading && (
          <div style={{
            ...styles.resultBox,
            borderColor: actionResult.ok ? '#4caf50' : '#f44336',
          }}>
            <div style={styles.resultHeader}>
              {actionResult.ok ? '✅' : '❌'} {actionResult.status || 'unknown'}
            </div>
            <pre style={styles.pre}>
              {JSON.stringify(actionResult, null, 2)}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
}

const styles = {
  container: {
    borderTop: '2px solid #ff9800',
    marginTop: 8,
    padding: '8px 10px',
    fontSize: 13,
    overflowY: 'auto',
    maxHeight: '60vh',
  },
  header: {
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    marginBottom: 8,
    flexWrap: 'wrap',
  },
  headerTitle: {
    fontWeight: 700,
    fontSize: 14,
  },
  badge: {
    background: '#ff9800',
    color: '#fff',
    fontSize: 10,
    fontWeight: 700,
    padding: '1px 6px',
    borderRadius: 3,
  },
  tabBadge: {
    background: '#4caf50',
    color: '#fff',
    fontSize: 10,
    padding: '1px 6px',
    borderRadius: 3,
  },
  tabBadgeWarn: {
    background: '#f44336',
    color: '#fff',
    fontSize: 10,
    padding: '1px 6px',
    borderRadius: 3,
  },
  section: {
    marginBottom: 10,
  },
  sectionTitle: {
    fontWeight: 600,
    marginBottom: 6,
  },
  label: {
    display: 'block',
    marginBottom: 6,
    fontSize: 12,
    fontWeight: 600,
  },
  input: {
    display: 'block',
    width: '100%',
    marginTop: 2,
    padding: '4px 6px',
    fontSize: 12,
    border: '1px solid #ccc',
    borderRadius: 3,
    boxSizing: 'border-box',
  },
  btn: {
    padding: '6px 12px',
    fontSize: 12,
    fontWeight: 600,
    cursor: 'pointer',
    border: '1px solid #1e3a5f',
    borderRadius: 3,
    background: '#1e3a5f',
    color: '#fff',
    marginBottom: 6,
    marginRight: 6,
  },
  btnDisabled: {
    padding: '6px 12px',
    fontSize: 12,
    fontWeight: 600,
    cursor: 'not-allowed',
    border: '1px solid #aaa',
    borderRadius: 3,
    background: '#aaa',
    color: '#fff',
    marginBottom: 6,
    marginRight: 6,
  },
  resultBox: {
    marginTop: 6,
    padding: 8,
    border: '1px solid #ccc',
    borderRadius: 4,
    background: '#fafafa',
    maxHeight: 300,
    overflow: 'auto',
  },
  resultHeader: {
    fontWeight: 600,
    marginBottom: 4,
  },
  pre: {
    whiteSpace: 'pre-wrap',
    wordBreak: 'break-word',
    fontSize: 11,
    margin: 0,
    maxHeight: 200,
    overflow: 'auto',
  },
  detailsSummary: {
    cursor: 'pointer',
    fontSize: 12,
    color: '#1a73e8',
    marginTop: 4,
  },
  errorBox: {
    padding: 8,
    background: '#ffebee',
    border: '1px solid #f44336',
    borderRadius: 4,
    color: '#c62828',
    fontSize: 12,
    marginBottom: 8,
    wordBreak: 'break-word',
  },
  loadingBox: {
    padding: '6px 8px',
    background: '#e3f2fd',
    border: '1px solid #2196f3',
    borderRadius: 4,
    color: '#0d47a1',
    fontSize: 12,
    marginBottom: 8,
  },
};
