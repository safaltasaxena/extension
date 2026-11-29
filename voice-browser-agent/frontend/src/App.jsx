/**
 * Root application component for the Voice Browser Agent side panel.
 *
 * Phase 3: Integrates the AgentPanel component for live execution progress,
 * approval cards, question answering, pause/resume/stop, and corrections.
 *
 * All backend communication is managed through the useBackend hook,
 * which routes messages via the Chrome extension background service worker.
 */
import React, { useState, useEffect } from 'react';
import { ConnectionStatus } from './components/ConnectionStatus.jsx';
import { TabInfo } from './components/TabInfo.jsx';
import { ConversationPanel } from './components/ConversationPanel.jsx';
import { CommandInput } from './components/CommandInput.jsx';
import { DiagnosticPanel } from './components/DiagnosticPanel.jsx';
import { AgentPanel } from './components/AgentPanel.jsx';
import { useBackend } from './hooks/useBackend.js';

/** Event types that should appear in the conversation panel (not just agent panel). */
const CONVERSATION_EVENT_TYPES = new Set([
  'TASK_CREATED', 'TASK_COMPLETED', 'TASK_FAILED', 'TASK_CANCELLED',
  'TASK_QUESTION', 'ERROR',
]);

export default function App() {
  const { connected, activeTab, submitCommand, lastEvent } = useBackend();

  const [entries, setEntries] = useState([]);
  const [showDiag, setShowDiag] = useState(false);
  const [showAgent, setShowAgent] = useState(true);

  /** Appends a new entry to the conversation panel. */
  function addEntry(type, text, meta = null) {
    setEntries((prev) => [...prev, { type, text, meta, timestamp: new Date() }]);
  }

  // ---------------------------------------------------------------------------
  // Reflect backend events in the conversation panel
  // ---------------------------------------------------------------------------
  useEffect(() => {
    if (!lastEvent) return;

    switch (lastEvent.type) {
      case 'TASK_CREATED':
        addEntry('status', `🚀 Task started — "${lastEvent.message || ''}"`);
        break;

      case 'TASK_COMPLETED': {
        const answerText = lastEvent.payload?.answer || lastEvent.message || 'Task completed.';
        const answerType = lastEvent.payload?.answer_type || 'action_confirmation';
        const prefix = answerType === 'action_confirmation' || lastEvent.payload?.conversational ? '✅ ' : '';
        addEntry('agent', `${prefix}${answerText}`, {
          answerType,
          evidence: lastEvent.payload?.evidence || [],
        });
        break;
      }

      case 'TASK_FAILED':
        addEntry('error', `❌ ${lastEvent.message || 'Task failed.'}`);
        break;

      case 'TASK_CANCELLED':
        addEntry('status', `🛑 Task cancelled.`);
        break;

      case 'TASK_QUESTION':
        addEntry('agent', `❓ ${lastEvent.message || lastEvent.payload?.question || ''}`);
        break;

      case 'TASK_EVENT':
        addEntry('agent', lastEvent.message || JSON.stringify(lastEvent));
        break;

      case 'ERROR':
        addEntry('error', lastEvent.message || 'An error occurred.');
        break;

      default:
        // Phase 3 progress events go to AgentPanel, not conversation.
        console.debug('[VBA] Event:', lastEvent.type);
    }
  }, [lastEvent]);

  // ---------------------------------------------------------------------------
  // Connection status notifications
  // ---------------------------------------------------------------------------
  useEffect(() => {
    addEntry('status', connected ? 'Connected to backend.' : 'Not connected to backend.');
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connected]);

  // ---------------------------------------------------------------------------
  // Handle command submission
  // ---------------------------------------------------------------------------
  function handleSubmit(text) {
    addEntry('user', text);
    submitCommand(text);
  }

  return (
    <div style={styles.root}>
      <header style={styles.header}>
        <span style={styles.title}>Voice Browser Agent</span>
        <span style={styles.phase}>Phase 3</span>
      </header>

      <ConnectionStatus connected={connected} />
      <TabInfo tab={activeTab} />

      {/* Agent execution panel (Phase 3) */}
      {showAgent && (
        <div style={styles.agentSection}>
          <AgentPanel lastEvent={lastEvent} connected={connected} activeTab={activeTab} />
        </div>
      )}

      <ConversationPanel entries={entries} />

      <CommandInput onSubmit={handleSubmit} disabled={!connected} />

      {/* Toggles */}
      <div style={styles.toggleBar}>
        <button
          onClick={() => setShowAgent((v) => !v)}
          style={styles.toggleBtn}
        >
          {showAgent ? '🤖 Hide Agent' : '🤖 Show Agent'}
        </button>
        <button
          onClick={() => setShowDiag((v) => !v)}
          style={styles.toggleBtn}
          title="Toggle diagnostic panel (dev only)"
        >
          {showDiag ? '🔧 Hide Diag' : '🔧 Show Diag'}
        </button>
      </div>
      {showDiag && <DiagnosticPanel />}
    </div>
  );
}

const styles = {
  root: {
    display: 'flex',
    flexDirection: 'column',
    height: '100vh',
    overflow: 'hidden',
  },
  header: {
    padding: '8px 12px',
    background: '#1e3a5f',
    color: '#fff',
    flexShrink: 0,
    display: 'flex',
    alignItems: 'center',
    gap: 8,
  },
  title: {
    fontWeight: 700,
    fontSize: 15,
    letterSpacing: '0.02em',
    flex: 1,
  },
  phase: {
    fontSize: 10,
    background: '#ff9800',
    color: '#fff',
    padding: '1px 6px',
    borderRadius: 10,
    fontWeight: 700,
  },
  agentSection: {
    flexShrink: 0,
    borderBottom: '1px solid #e0e0e0',
    maxHeight: '45vh',
    overflowY: 'auto',
  },
  toggleBar: {
    display: 'flex',
    gap: 6,
    padding: '4px 8px',
    flexShrink: 0,
    justifyContent: 'center',
  },
  toggleBtn: {
    fontSize: 11,
    padding: '3px 10px',
    cursor: 'pointer',
    background: 'transparent',
    border: '1px solid #999',
    borderRadius: 3,
    color: '#666',
  },
};
