/**
 * AgentPanel — live execution progress display for Phase 3.
 *
 * Shows:
 *   - Current task goal and status badge.
 *   - Live event timeline (progress, warnings, questions, approvals).
 *   - Approval card with approve/reject buttons.
 *   - Question input for ASK_USER responses.
 *   - Pause / Resume / Stop controls.
 *   - Correction input (send while task is running to change a value).
 *
 * All communication goes through the Chrome extension background worker
 * via chrome.runtime.sendMessage, using the existing sendMessage helper
 * pattern from DiagnosticPanel (callback + 10s timeout).
 *
 * REST endpoints (/tasks/{id}/pause, /resume, /cancel, /approval, /message)
 * are called directly from the side panel via fetch to the backend.
 * The backend URL is read from the same ws URL logic.
 */
import React, { useState, useEffect, useRef, useCallback } from 'react';

/** Default backend base URL — overridden by chrome.storage.local.backendWsUrl when available. */
const DEFAULT_BACKEND_URL = 'http://127.0.0.1:8000';

/**
 * Derive HTTP base URL from the extension's configured WebSocket URL
 * (chrome.storage.local.backendWsUrl), falling back to DEFAULT_BACKEND_URL.
 */
async function resolveBackendUrl() {
  try {
    if (typeof chrome !== 'undefined' && chrome.storage?.local?.get) {
      const data = await chrome.storage.local.get('backendWsUrl');
      if (data?.backendWsUrl) {
        return data.backendWsUrl
          .replace(/^wss:/i, 'https:')
          .replace(/^ws:/i, 'http:')
          .replace(/\/ws\/?$/i, '');
      }
    }
  } catch {
    // Fallback when running outside extension context (e.g. unit tests).
  }
  return DEFAULT_BACKEND_URL;
}

/** Maximum timeline entries to keep (prevents unbounded memory). */
const MAX_TIMELINE = 80;

/** Event types that represent the terminal state. */
const TERMINAL_EVENTS = new Set([
  'TASK_COMPLETED', 'TASK_FAILED', 'TASK_CANCELLED',
]);

/** Status badge colours. */
const STATUS_COLORS = {
  created: '#607d8b',
  running: '#1976d2',
  waiting_for_input: '#f57c00',
  waiting_for_approval: '#7b1fa2',
  paused: '#546e7a',
  completed: '#388e3c',
  failed: '#d32f2f',
  cancelled: '#757575',
};

export function AgentPanel({ lastEvent, connected = false, activeTab = null }) {
  const [taskId, setTaskId] = useState(null);
  const [taskVersion, setTaskVersion] = useState(1);
  const [status, setStatus] = useState(null);
  const [timeline, setTimeline] = useState([]);
  const [pendingApproval, setPendingApproval] = useState(null);
  const [pendingQuestion, setPendingQuestion] = useState(null);
  const [replyText, setReplyText] = useState('');
  const [correctionText, setCorrectionText] = useState('');
  const [loading, setLoading] = useState(false);
  const timelineEndRef = useRef(null);
  const taskIdRef = useRef(null);
  const statusRef = useRef(null);
  const lastSeqRef = useRef(0);

  const applyEvent = useCallback((ev) => {
    if (!ev || !ev.type) return;

    const currentIsTerminal =
      !statusRef.current ||
      statusRef.current === 'completed' ||
      statusRef.current === 'failed' ||
      statusRef.current === 'cancelled';

    const isNewTaskStart =
      ev.type === 'TASK_CREATED' ||
      (ev.task_id &&
        ev.task_id !== taskIdRef.current &&
        ev.type !== 'TASK_CANCELLED' &&
        (currentIsTerminal ||
          ev.type === 'TASK_RUNNING' ||
          ev.type === 'TASK_APPROVAL_REQUIRED' ||
          ev.type === 'TASK_QUESTION'));

    if (isNewTaskStart) {
      taskIdRef.current = ev.task_id;
      statusRef.current = ev.status || 'created';
      lastSeqRef.current = 0;
      setTaskId(ev.task_id);
      setTaskVersion(ev.version || 1);
      setStatus(ev.status || 'created');
      setTimeline([]);
      setPendingApproval(null);
      setPendingQuestion(null);
      setCorrectionText('');
      setReplyText('');
    }

    if (!taskIdRef.current && ev.task_id) {
      taskIdRef.current = ev.task_id;
      setTaskId(ev.task_id);
    }
    if (ev.task_id && ev.task_id !== taskIdRef.current) return;

    // Deduplicate replayed events by monotonic sequence number.
    if (ev.seq != null) {
      if (ev.seq <= lastSeqRef.current && ev.type !== 'TASK_CREATED') return;
      lastSeqRef.current = ev.seq;
    }

    if (ev.version) setTaskVersion(ev.version);
    if (ev.status) {
      statusRef.current = ev.status;
      setStatus(ev.status);
    }

    const entry = {
      id: ev.seq != null ? `seq-${ev.seq}` : Date.now() + Math.random(),
      type: ev.type,
      message: ev.message || '',
      ts: new Date().toLocaleTimeString(),
    };
    setTimeline((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.type === 'TASK_WARNING' && entry.type === 'TASK_WARNING' && last.message === entry.message) {
        return prev;
      }
      return [...prev.slice(-MAX_TIMELINE + 1), entry];
    });

    if (ev.type === 'TASK_APPROVAL_REQUIRED' && ev.payload?.approval) {
      setPendingApproval({
        ...ev.payload.approval,
        taskVersion: ev.version,
      });
    } else if (
      TERMINAL_EVENTS.has(ev.type) ||
      ev.type === 'TASK_RUNNING' ||
      ev.type === 'TASK_PAUSED'
    ) {
      setPendingApproval(null);
    } else if (ev.version != null) {
      setPendingApproval((prev) =>
        prev && prev.taskVersion !== ev.version ? null : prev
      );
    }

    if (ev.type === 'TASK_QUESTION') {
      setPendingQuestion(ev.payload?.question || ev.message);
    } else if (TERMINAL_EVENTS.has(ev.type)) {
      setPendingQuestion(null);
    }
  }, []);

  // ── Restore authoritative state & missed events on reconnect / navigation ──
  // Adapted from nanobrowser/nanobrowser (Apache-2.0) src/side-panel/client.ts (sinceSeq).
  useEffect(() => {
    if (!connected) return;
    let aborted = false;
    (async () => {
      try {
        const baseUrl = await resolveBackendUrl();
        const params = new URLSearchParams();
        if (activeTab?.id != null) params.set('tab_id', String(activeTab.id));
        if (lastSeqRef.current > 0) params.set('since_seq', String(lastSeqRef.current));
        const resp = await fetch(`${baseUrl}/tasks/active?${params.toString()}`);
        if (!resp.ok || aborted) return;
        const data = await resp.json();
        if (aborted || !data?.task) return;
        const t = data.task;
        if (taskIdRef.current !== t.task_id) {
          taskIdRef.current = t.task_id;
          lastSeqRef.current = 0;
          setTaskId(t.task_id);
          setTimeline([]);
        }
        setTaskVersion(t.version || 1);
        setStatus(t.status || 'running');
        if (t.pending_approval) {
          setPendingApproval({ ...t.pending_approval, taskVersion: t.version });
        } else {
          setPendingApproval(null);
        }
        if (Array.isArray(data.events)) {
          for (const ev of data.events) applyEvent(ev);
        }
      } catch {
        // Ignore transient restore errors; WS events remain live.
      }
    })();
    return () => { aborted = true; };
  }, [connected, activeTab?.id, activeTab?.url, applyEvent]);

  // ── Process incoming backend events ───────────────────────────────────────
  useEffect(() => {
    applyEvent(lastEvent);
  }, [lastEvent, applyEvent]);

  // Auto-scroll timeline.
  useEffect(() => {
    timelineEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [timeline]);

  // ── REST helpers ─────────────────────────────────────────────────────────

  const syncActiveTask = useCallback(async () => {
    try {
      const baseUrl = await resolveBackendUrl();
      const params = new URLSearchParams();
      if (activeTab?.id != null) params.set('tab_id', String(activeTab.id));
      const resp = await fetch(`${baseUrl}/tasks/active?${params.toString()}`);
      if (!resp.ok) return;
      const data = await resp.json();
      if (!data?.task) return;
      const t = data.task;
      if (taskIdRef.current !== t.task_id) {
        taskIdRef.current = t.task_id;
        lastSeqRef.current = 0;
        setTaskId(t.task_id);
        setTimeline([]);
      }
      setTaskVersion(t.version || 1);
      setStatus(t.status || 'running');
      if (t.pending_approval) {
        setPendingApproval({ ...t.pending_approval, taskVersion: t.version });
      } else {
        setPendingApproval(null);
      }
      if (Array.isArray(data.events)) {
        for (const ev of data.events) applyEvent(ev);
      }
    } catch {
      // Ignore transient sync errors.
    }
  }, [activeTab?.id, applyEvent]);

  const post = useCallback(async (path, body = null) => {
    setLoading(true);
    try {
      const baseUrl = await resolveBackendUrl();
      const opts = { method: 'POST', headers: { 'Content-Type': 'application/json' } };
      if (body) opts.body = JSON.stringify(body);
      const resp = await fetch(`${baseUrl}${path}`, opts);
      if (!resp.ok) {
        if (resp.status === 409) {
          await syncActiveTask();
        }
        const err = await resp.json().catch(() => ({ detail: resp.statusText }));
        throw new Error(err.detail || resp.statusText);
      }
      return await resp.json();
    } finally {
      setLoading(false);
    }
  }, [syncActiveTask]);

  const handlePause = useCallback(async () => {
    if (!taskId) return;
    await post(`/tasks/${taskId}/pause`).catch(console.error);
  }, [taskId, post]);

  const handleResume = useCallback(async () => {
    if (!taskId) return;
    await post(`/tasks/${taskId}/resume`).catch(console.error);
  }, [taskId, post]);

  const handleStop = useCallback(async () => {
    if (!taskId) return;
    await post(`/tasks/${taskId}/cancel`).catch(console.error);
  }, [taskId, post]);

  const handleApprove = useCallback(async (approved) => {
    if (!taskId || !pendingApproval) return;
    try {
      await post(`/tasks/${taskId}/approval`, {
        approved,
        task_version: pendingApproval.taskVersion || taskVersion,
      });
      setPendingApproval(null);
    } catch (err) {
      console.error('[AgentPanel] approval failed:', err);
    }
  }, [taskId, pendingApproval, taskVersion, post]);

  const handleReply = useCallback(async () => {
    if (!taskId || !replyText.trim()) return;
    try {
      await post(`/tasks/${taskId}/message`, { text: replyText.trim() });
      setReplyText('');
      setPendingQuestion(null);
    } catch (err) {
      console.error('[AgentPanel] reply failed:', err);
    }
  }, [taskId, replyText, post]);

  const handleCorrection = useCallback(async () => {
    if (!taskId || !correctionText.trim()) return;
    try {
      await post(`/tasks/${taskId}/message`, { text: correctionText.trim() });
      setCorrectionText('');
    } catch (err) {
      console.error('[AgentPanel] correction failed:', err);
    }
  }, [taskId, correctionText, post]);

  // ── No task yet ───────────────────────────────────────────────────────────
  if (!taskId) {
    return (
      <div style={s.placeholder}>
        Submit a command to start the agent.
      </div>
    );
  }

  const isTerminal = status && TERMINAL_EVENTS.has(
    status === 'completed' ? 'TASK_COMPLETED'
    : status === 'failed' ? 'TASK_FAILED'
    : status === 'cancelled' ? 'TASK_CANCELLED' : ''
  );
  const isPaused = status === 'paused';
  const isRunning = status === 'created' || status === 'running' || status === 'waiting_for_input' || status === 'waiting_for_approval';

  return (
    <div style={s.root}>
      {/* Status bar */}
      <div style={s.statusBar}>
        <span style={{ ...s.badge, background: STATUS_COLORS[status] || '#607d8b' }}>
          {status || 'unknown'}
        </span>
        <span style={s.taskId}>Task {taskId?.slice(0, 8)}…</span>
        <span style={s.version}>v{taskVersion}</span>
      </div>

      {/* Controls */}
      <div style={s.controls}>
        {isRunning && !isPaused && (
          <button onClick={handlePause} disabled={loading} style={s.btn}>
            ⏸ Pause
          </button>
        )}
        {isPaused && (
          <button onClick={handleResume} disabled={loading} style={{ ...s.btn, background: '#388e3c' }}>
            ▶ Resume
          </button>
        )}
        {!isTerminal && (
          <button onClick={handleStop} disabled={loading} style={{ ...s.btn, background: '#d32f2f' }}>
            ⏹ Stop
          </button>
        )}
      </div>

      {/* Approval card */}
      {pendingApproval && (
        <div style={s.approvalCard}>
          <div style={s.approvalTitle}>⚠️ Approval Required</div>
          <div style={s.approvalDetail}>
            <strong>Action:</strong> {pendingApproval.action_type}<br />
            <strong>Reason:</strong> {pendingApproval.reason}<br />
            {pendingApproval.target && <><strong>Target:</strong> {pendingApproval.target}<br /></>}
            {pendingApproval.payload && (
              <details style={{ marginTop: 4 }}>
                <summary style={{ cursor: 'pointer', fontSize: 11 }}>Payload</summary>
                <pre style={s.pre}>{JSON.stringify(pendingApproval.payload, null, 2)}</pre>
              </details>
            )}
          </div>
          <div style={s.approvalButtons}>
            <button onClick={() => handleApprove(true)} disabled={loading} style={{ ...s.btn, background: '#388e3c' }}>
              ✓ Approve
            </button>
            <button onClick={() => handleApprove(false)} disabled={loading} style={{ ...s.btn, background: '#d32f2f' }}>
              ✗ Reject
            </button>
          </div>
        </div>
      )}

      {/* Question / clarification input */}
      {pendingQuestion && (
        <div style={s.questionCard}>
          <div style={s.questionText}>❓ {pendingQuestion}</div>
          <div style={s.inputRow}>
            <input
              type="text"
              value={replyText}
              onChange={(e) => setReplyText(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleReply()}
              placeholder="Your answer…"
              style={s.input}
            />
            <button onClick={handleReply} disabled={loading || !replyText.trim()} style={s.sendBtn}>
              Send
            </button>
          </div>
        </div>
      )}

      {/* Timeline */}
      <div style={s.timeline}>
        {timeline.map((entry) => (
          <div key={entry.id} style={{ ...s.timelineEntry, ...timelineStyle(entry.type) }}>
            <span style={s.ts}>{entry.ts}</span>
            <span style={s.msg}>{entry.message}</span>
          </div>
        ))}
        <div ref={timelineEndRef} />
      </div>

      {/* Correction input (always visible while task is non-terminal) */}
      {!isTerminal && (
        <div style={s.correctionRow}>
          <input
            type="text"
            value={correctionText}
            onChange={(e) => setCorrectionText(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleCorrection()}
            placeholder="Correct or add info (e.g. 'use 75000 instead')"
            style={{ ...s.input, flex: 1 }}
          />
          <button
            onClick={handleCorrection}
            disabled={loading || !correctionText.trim()}
            style={s.sendBtn}
          >
            ↩ Send
          </button>
        </div>
      )}
    </div>
  );
}

function timelineStyle(type) {
  if (type === 'TASK_COMPLETED') return { color: '#1b5e20', fontWeight: 600 };
  if (type === 'TASK_FAILED') return { color: '#b71c1c', fontWeight: 600 };
  if (type === 'TASK_CANCELLED') return { color: '#455a64', fontStyle: 'italic' };
  if (type === 'TASK_WARNING') return { color: '#e65100' };
  if (type === 'TASK_QUESTION') return { color: '#6a1b9a', fontWeight: 600 };
  if (type === 'TASK_APPROVAL_REQUIRED') return { color: '#4a148c', fontWeight: 700 };
  if (type === 'TASK_PROGRESS') return { color: '#01579b' };
  return { color: '#37474f' };
}

const s = {
  root: { padding: '8px 10px', fontSize: 13, display: 'flex', flexDirection: 'column', gap: 6 },
  placeholder: { padding: 12, color: '#78909c', fontSize: 12, textAlign: 'center' },
  statusBar: { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
  badge: { color: '#fff', fontSize: 11, fontWeight: 700, padding: '2px 8px', borderRadius: 10 },
  taskId: { fontSize: 11, color: '#78909c', fontFamily: 'monospace' },
  version: { fontSize: 11, color: '#90a4ae' },
  controls: { display: 'flex', gap: 6, flexWrap: 'wrap' },
  btn: {
    fontSize: 12, fontWeight: 600, cursor: 'pointer', padding: '4px 10px',
    border: 'none', borderRadius: 4, color: '#fff', background: '#1976d2',
  },
  approvalCard: {
    background: '#fff3e0', border: '1px solid #ff9800', borderRadius: 6,
    padding: '8px 10px',
  },
  approvalTitle: { fontWeight: 700, color: '#e65100', marginBottom: 4 },
  approvalDetail: { fontSize: 12, color: '#37474f', marginBottom: 6, lineHeight: 1.5 },
  approvalButtons: { display: 'flex', gap: 8 },
  questionCard: {
    background: '#ede7f6', border: '1px solid #9c27b0', borderRadius: 6,
    padding: '8px 10px',
  },
  questionText: { fontWeight: 600, color: '#4a148c', marginBottom: 6, fontSize: 12 },
  inputRow: { display: 'flex', gap: 6 },
  input: {
    flex: 1, fontSize: 12, padding: '4px 8px', border: '1px solid #ccc',
    borderRadius: 4, boxSizing: 'border-box',
  },
  sendBtn: {
    fontSize: 12, padding: '4px 10px', cursor: 'pointer', border: 'none',
    borderRadius: 4, background: '#1976d2', color: '#fff', fontWeight: 600,
  },
  timeline: {
    maxHeight: 200, overflowY: 'auto', borderTop: '1px solid #eceff1',
    paddingTop: 4, display: 'flex', flexDirection: 'column', gap: 2,
  },
  timelineEntry: { display: 'flex', gap: 6, fontSize: 12, lineHeight: 1.4 },
  ts: { color: '#90a4ae', fontSize: 11, flexShrink: 0, paddingTop: 1 },
  msg: { flex: 1, wordBreak: 'break-word' },
  correctionRow: {
    display: 'flex', gap: 6, borderTop: '1px solid #eceff1', paddingTop: 6,
  },
  pre: { fontSize: 11, whiteSpace: 'pre-wrap', margin: 0, overflowX: 'auto' },
};
