/**
 * Root application component for the Voice Browser Agent side panel.
 *
 * Phase 3: Integrates the AgentPanel component for live execution progress,
 * approval cards, question answering, pause/resume/stop, and corrections.
 *
 * All backend communication is managed through the useBackend hook,
 * which routes messages via the Chrome extension background service worker.
 */
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { ConnectionStatus } from './components/ConnectionStatus.jsx';
import { TabInfo } from './components/TabInfo.jsx';
import { ConversationPanel } from './components/ConversationPanel.jsx';
import { CommandInput } from './components/CommandInput.jsx';
import { DiagnosticPanel } from './components/DiagnosticPanel.jsx';
import { AgentPanel } from './components/AgentPanel.jsx';
import { AuthScreen } from './components/AuthScreen.jsx';
import { HistoryDrawer } from './components/HistoryDrawer.jsx';
import { MemorySettingsModal } from './components/MemorySettingsModal.jsx';
import { isExtensionRuntime, useBackend } from './hooks/useBackend.js';
import { authFetch } from './lib/backendConfig.js';
import { isAuthConfigured, restoreSession, signOut } from './lib/supabaseAuth.js';

/** Event types that should appear in the conversation panel (not just agent panel). */
const CONVERSATION_EVENT_TYPES = new Set([
  'TASK_CREATED', 'TASK_COMPLETED', 'TASK_FAILED', 'TASK_CANCELLED',
  'TASK_QUESTION', 'ERROR',
]);

export default function App() {
  const authEnabled = isAuthConfigured();
  const [session, setSession] = useState(null);
  const [authReady, setAuthReady] = useState(!authEnabled);

  const { connected, connectionState, activeTab, submitCommand, lastEvent } = useBackend();

  const [entries, setEntries] = useState([]);
  const [showDiag, setShowDiag] = useState(false);
  const [showAgent, setShowAgent] = useState(true);
  const [showHistory, setShowHistory] = useState(false);
  const [showSettings, setShowSettings] = useState(false);

  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const activeConversationIdRef = useRef(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [memories, setMemories] = useState([]);
  const [settings, setSettings] = useState({ memory_enabled: true, high_contrast: false, reduced_motion: false });

  useEffect(() => {
    activeConversationIdRef.current = activeConversationId;
  }, [activeConversationId]);

  useEffect(() => {
    if (typeof document !== 'undefined') {
      if (settings?.high_contrast) {
        document.documentElement.setAttribute('data-high-contrast', 'true');
      } else {
        document.documentElement.removeAttribute('data-high-contrast');
      }
    }
  }, [settings?.high_contrast]);

  const accessToken = session?.access_token || null;

  useEffect(() => {
    if (!authEnabled) return;
    restoreSession()
      .then((s) => setSession(s))
      .finally(() => setAuthReady(true));
  }, [authEnabled]);

  const loadConversations = useCallback(async () => {
    if (authEnabled && !accessToken) return;
    setHistoryLoading(true);
    try {
      const resp = await authFetch('/api/conversations', {}, accessToken);
      if (resp.ok) {
        const data = await resp.json();
        setConversations(data.conversations || []);
      }
    } catch {
      // Ignore offline/disconnected fetch
    } finally {
      setHistoryLoading(false);
    }
  }, [authEnabled, accessToken]);

  const loadMemoriesAndSettings = useCallback(async () => {
    if (authEnabled && !accessToken) return;
    try {
      const [mResp, sResp] = await Promise.all([
        authFetch('/api/memories', {}, accessToken),
        authFetch('/api/settings', {}, accessToken),
      ]);
      if (mResp.ok) {
        const mData = await mResp.json();
        setMemories(mData.memories || []);
      }
      if (sResp.ok) {
        const sData = await sResp.json();
        if (sData.settings) setSettings(sData.settings);
      }
    } catch {
      // Ignore offline/disconnected fetch
    }
  }, [authEnabled, accessToken]);

  useEffect(() => {
    if (connected && (!authEnabled || accessToken)) {
      loadConversations();
      loadMemoriesAndSettings();
    }
  }, [connected, authEnabled, accessToken, loadConversations, loadMemoriesAndSettings]);

  /** Appends a new entry to the conversation panel. */
  function addEntry(type, text, meta = null) {
    setEntries((prev) => [...prev, { type, text, meta, timestamp: new Date() }]);
  }

  // ---------------------------------------------------------------------------
  // Reflect backend events in the conversation panel
  // ---------------------------------------------------------------------------
  useEffect(() => {
    if (!lastEvent) return;

    const evConvId = lastEvent.payload?.conversation_id || null;
    if (evConvId && !activeConversationIdRef.current) {
      activeConversationIdRef.current = evConvId;
      setActiveConversationId(evConvId);
    }
    const belongsToOtherConversation =
      Boolean(evConvId && activeConversationIdRef.current && evConvId !== activeConversationIdRef.current);

    if (belongsToOtherConversation) {
      if (lastEvent.type === 'TASK_COMPLETED' || lastEvent.type === 'TASK_FAILED' || lastEvent.type === 'TASK_CANCELLED') {
        loadConversations();
      }
      return;
    }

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
        loadConversations();
        loadMemoriesAndSettings();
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

      case 'AGENT_OBSERVE':
      case 'AGENT_EXECUTE':
        if (!isExtensionRuntime()) {
          addEntry(
            'status',
            'Browser-tab automation requires the Chrome MV3 extension. Download & load the unpacked extension to inspect or act on external browser tabs.'
          );
        }
        break;

      case 'ERROR':
        addEntry('error', lastEvent.message || 'An error occurred.');
        break;

      default:
        console.debug('[VBA] Event:', lastEvent.type);
    }
  }, [lastEvent, loadConversations, loadMemoriesAndSettings]);

  // ---------------------------------------------------------------------------
  // Connection status notifications
  // ---------------------------------------------------------------------------
  useEffect(() => {
    addEntry('status', connected ? 'Connected to backend.' : 'Not connected to backend.');
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connected]);

  // ---------------------------------------------------------------------------
  // Conversation, memory, and auth handlers
  // ---------------------------------------------------------------------------
  async function handleNewConversation() {
    setActiveConversationId(null);
    setEntries([]);
    setShowHistory(false);
    if (!authEnabled || accessToken) {
      try {
        const resp = await authFetch('/api/conversations', {
          method: 'POST',
          body: JSON.stringify({ title: 'New Conversation' }),
        }, accessToken);
        if (resp.ok) {
          const data = await resp.json();
          if (data.conversation?.id) {
            setActiveConversationId(data.conversation.id);
            await loadConversations();
          }
        }
      } catch {
        // Ignore if offline
      }
    }
  }

  async function handleSelectConversation(cid) {
    setActiveConversationId(cid);
    setShowHistory(false);
    try {
      const resp = await authFetch(`/api/conversations/${cid}/messages`, {}, accessToken);
      if (resp.ok) {
        const data = await resp.json();
        const mapped = (data.messages || []).map((m) => ({
          type: m.role === 'user' ? 'user' : m.message_type === 'error' ? 'error' : 'agent',
          text: m.content,
          meta: m.answer_type ? { answerType: m.answer_type } : null,
          timestamp: new Date(m.created_at),
        }));
        setEntries(mapped);
      }
    } catch {
      // Ignore
    }
  }

  async function handleRenameConversation(cid, title) {
    await authFetch(`/api/conversations/${cid}`, {
      method: 'PATCH',
      body: JSON.stringify({ title }),
    }, accessToken).catch(() => {});
    await loadConversations();
  }

  async function handleDeleteConversation(cid) {
    await authFetch(`/api/conversations/${cid}`, { method: 'DELETE' }, accessToken).catch(() => {});
    if (cid === activeConversationId) {
      setActiveConversationId(null);
      setEntries([]);
    }
    await loadConversations();
  }

  async function handleUpdateSettings(patch) {
    const resp = await authFetch('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(patch),
    }, accessToken).catch(() => null);
    if (resp?.ok) {
      const data = await resp.json();
      if (data.settings) setSettings(data.settings);
    }
  }

  async function handleEditMemory(id, content) {
    await authFetch(`/api/memories/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ content }),
    }, accessToken).catch(() => {});
    await loadMemoriesAndSettings();
  }

  async function handleDeleteMemory(id) {
    await authFetch(`/api/memories/${id}`, { method: 'DELETE' }, accessToken).catch(() => {});
    await loadMemoriesAndSettings();
  }

  async function handleClearAllMemories() {
    await authFetch('/api/memories', { method: 'DELETE' }, accessToken).catch(() => {});
    await loadMemoriesAndSettings();
  }

  async function handleSignOut() {
    await signOut(accessToken);
    setSession(null);
    setEntries([]);
    setConversations([]);
    setActiveConversationId(null);
    activeConversationIdRef.current = null;
    setMemories([]);
    setSettings({ memory_enabled: true, high_contrast: false, reduced_motion: false });
    if (typeof document !== 'undefined') {
      document.documentElement.removeAttribute('data-high-contrast');
    }
    setShowHistory(false);
    setShowSettings(false);
  }

  function handleSubmit(text) {
    addEntry('user', text);
    submitCommand(text, activeConversationId);
  }

  if (authEnabled && !authReady) {
    return (
      <main style={styles.root} aria-busy="true">
        <p style={{ padding: 16 }}>Restoring session…</p>
      </main>
    );
  }

  if (authEnabled && !session) {
    return <AuthScreen onAuthenticated={(s) => setSession(s)} />;
  }

  const rootClass = [
    settings?.high_contrast ? 'vba-high-contrast' : '',
    settings?.reduced_motion ? 'vba-reduced-motion' : '',
  ].filter(Boolean).join(' ');

  return (
    <div style={styles.root} className={rootClass}>
      <header style={styles.header}>
        <span style={styles.title}>Voice Browser Agent</span>
        <button
          type="button"
          onClick={() => { setShowHistory((v) => !v); setShowSettings(false); loadConversations(); }}
          aria-expanded={showHistory}
          style={styles.headerBtn}
        >
          History
        </button>
        <button
          type="button"
          onClick={handleNewConversation}
          style={styles.headerBtn}
          aria-label="Start new conversation"
        >
          + New
        </button>
        <button
          type="button"
          onClick={() => { setShowSettings((v) => !v); setShowHistory(false); loadMemoriesAndSettings(); }}
          aria-expanded={showSettings}
          style={styles.headerBtn}
        >
          Settings
        </button>
        {authEnabled && (
          <button type="button" onClick={handleSignOut} style={styles.headerBtn}>
            Sign Out
          </button>
        )}
      </header>

      <ConnectionStatus connected={connected} connectionState={connectionState} />
      <TabInfo tab={activeTab} />

      {!isExtensionRuntime() && (
        <aside style={styles.evalBanner} aria-label="Web evaluation mode notice">
          <strong>Offline Web Evaluation Mode</strong> (simulated AI via <code>MOCK_LLM=1</code>, no API keys required):
          conversation history, deterministic memory commands (e.g. <code>Remember that my preferred country is India.</code>),
          and accessibility controls run here. Live Groq inference &amp; Supabase Auth require configured credentials, and live
          webpage automation requires the Chrome extension:{' '}
          <a
            href="https://extension-7g6.pages.dev/downloads/voice-browser-agent-extension.zip"
            style={styles.evalLink}
          >
            Download Extension ZIP
          </a>{' '}
          &middot;{' '}
          <a
            href="https://extension-7g6.pages.dev/#install"
            target="_blank"
            rel="noopener noreferrer"
            style={styles.evalLink}
          >
            Install Guide
          </a>
        </aside>
      )}

      <HistoryDrawer
        open={showHistory}
        conversations={conversations}
        activeConversationId={activeConversationId}
        loading={historyLoading}
        onClose={() => setShowHistory(false)}
        onNewConversation={handleNewConversation}
        onSelectConversation={handleSelectConversation}
        onRenameConversation={handleRenameConversation}
        onDeleteConversation={handleDeleteConversation}
      />

      <MemorySettingsModal
        open={showSettings}
        memories={memories}
        settings={settings}
        onClose={() => setShowSettings(false)}
        onUpdateSettings={handleUpdateSettings}
        onEditMemory={handleEditMemory}
        onDeleteMemory={handleDeleteMemory}
        onClearAllMemories={handleClearAllMemories}
      />

      {showAgent && (
        <div style={styles.agentSection}>
          <AgentPanel
            lastEvent={lastEvent}
            connected={connected}
            activeTab={activeTab}
            accessToken={accessToken}
          />
        </div>
      )}

      <ConversationPanel entries={entries} />

      <CommandInput onSubmit={handleSubmit} disabled={!connected} />

      <div style={styles.toggleBar}>
        <button
          type="button"
          onClick={() => setShowAgent((v) => !v)}
          style={styles.toggleBtn}
        >
          {showAgent ? '🤖 Hide Agent' : '🤖 Show Agent'}
        </button>
        <button
          type="button"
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
  headerBtn: {
    fontSize: 11,
    padding: '3px 7px',
    borderRadius: 4,
    border: '1px solid rgba(255,255,255,0.45)',
    background: 'rgba(255,255,255,0.12)',
    color: '#ffffff',
    fontWeight: 600,
    cursor: 'pointer',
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
  evalBanner: {
    padding: '8px 12px',
    background: '#f5f3ff',
    borderBottom: '1px solid #ddd6fe',
    color: '#1e1b4b',
    fontSize: 12,
    lineHeight: 1.45,
    flexShrink: 0,
  },
  evalLink: {
    color: '#5b21b6',
    fontWeight: 700,
  },
};
