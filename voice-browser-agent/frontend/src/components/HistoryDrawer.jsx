/**
 * HistoryDrawer — compact accessible conversation history switcher for the side panel.
 */
import React, { useEffect, useState } from 'react';

export function HistoryDrawer({
  open,
  conversations,
  activeConversationId,
  loading,
  onClose,
  onNewConversation,
  onSelectConversation,
  onRenameConversation,
  onDeleteConversation,
}) {
  const [editingId, setEditingId] = useState(null);
  const [draftTitle, setDraftTitle] = useState('');

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e) {
      if (e.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <section
      role="dialog"
      aria-modal="true"
      aria-labelledby="history-title"
      style={styles.panel}
    >
      <div style={styles.header}>
        <h2 id="history-title" style={styles.title}>Conversations</h2>
        <div style={styles.headerActions}>
          <button type="button" onClick={onNewConversation} style={styles.newBtn}>
            + New
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close conversation history"
            style={styles.closeBtn}
          >
            Close
          </button>
        </div>
      </div>

      {loading && (
        <p role="status" aria-live="polite" style={styles.empty}>
          Loading conversations…
        </p>
      )}

      {!loading && conversations.length === 0 && (
        <p style={styles.empty}>
          No saved conversations yet. Send a command to start one.
        </p>
      )}

      <ul style={styles.list} aria-label="Saved conversations">
        {conversations.map((conv) => {
          const isActive = conv.id === activeConversationId;
          const isEditing = editingId === conv.id;
          return (
            <li
              key={conv.id}
              style={{
                ...styles.item,
                ...(isActive ? styles.itemActive : {}),
              }}
            >
              {isEditing ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (draftTitle.trim()) {
                      onRenameConversation(conv.id, draftTitle.trim());
                    }
                    setEditingId(null);
                  }}
                  style={styles.editForm}
                >
                  <label htmlFor={`rename-${conv.id}`} className="sr-only" style={styles.srOnly}>
                    Rename conversation
                  </label>
                  <input
                    id={`rename-${conv.id}`}
                    value={draftTitle}
                    onChange={(e) => setDraftTitle(e.target.value)}
                    style={styles.editInput}
                    autoFocus
                  />
                  <button type="submit" style={styles.smallBtn}>Save</button>
                </form>
              ) : (
                <div style={styles.itemRow}>
                  <button
                    type="button"
                    onClick={() => onSelectConversation(conv.id)}
                    aria-current={isActive ? 'true' : undefined}
                    style={styles.selectBtn}
                  >
                    {conv.title || 'Untitled Conversation'}
                  </button>
                  <div style={styles.itemActions}>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingId(conv.id);
                        setDraftTitle(conv.title || '');
                      }}
                      aria-label={`Rename ${conv.title || 'conversation'}`}
                      style={styles.smallBtn}
                    >
                      Rename
                    </button>
                    <button
                      type="button"
                      onClick={() => onDeleteConversation(conv.id)}
                      aria-label={`Delete ${conv.title || 'conversation'}`}
                      style={styles.deleteBtn}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

const styles = {
  panel: {
    border: '1px solid #d1d5db',
    borderRadius: 8,
    backgroundColor: '#f9fafb',
    padding: 10,
    display: 'flex',
    flexDirection: 'column',
    gap: 8,
    maxHeight: 240,
    overflowY: 'auto',
  },
  header: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  title: {
    margin: 0,
    fontSize: 13,
    fontWeight: 700,
    color: '#111827',
  },
  headerActions: {
    display: 'flex',
    gap: 6,
  },
  newBtn: {
    padding: '4px 8px',
    fontSize: 11,
    fontWeight: 600,
    borderRadius: 4,
    border: 'none',
    backgroundColor: '#1d4ed8',
    color: '#ffffff',
    cursor: 'pointer',
  },
  closeBtn: {
    padding: '4px 8px',
    fontSize: 11,
    fontWeight: 600,
    borderRadius: 4,
    border: '1px solid #9ca3af',
    backgroundColor: '#ffffff',
    color: '#1f2937',
    cursor: 'pointer',
  },
  empty: {
    margin: 0,
    fontSize: 12,
    color: '#4b5563',
  },
  list: {
    listStyle: 'none',
    margin: 0,
    padding: 0,
    display: 'flex',
    flexDirection: 'column',
    gap: 4,
  },
  item: {
    border: '1px solid #e5e7eb',
    borderRadius: 6,
    backgroundColor: '#ffffff',
    padding: '6px 8px',
  },
  itemActive: {
    borderColor: '#1d4ed8',
    backgroundColor: '#eff6ff',
  },
  itemRow: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: 6,
  },
  selectBtn: {
    flex: 1,
    textAlign: 'left',
    background: 'none',
    border: 'none',
    fontSize: 12,
    fontWeight: 600,
    color: '#111827',
    cursor: 'pointer',
    overflow: 'hidden',
    textOverflow: 'ellipsis',
    whiteSpace: 'nowrap',
  },
  itemActions: {
    display: 'flex',
    gap: 4,
  },
  smallBtn: {
    padding: '2px 6px',
    fontSize: 11,
    borderRadius: 4,
    border: '1px solid #9ca3af',
    backgroundColor: '#ffffff',
    color: '#1f2937',
    cursor: 'pointer',
  },
  deleteBtn: {
    padding: '2px 6px',
    fontSize: 11,
    borderRadius: 4,
    border: '1px solid #dc2626',
    backgroundColor: '#fef2f2',
    color: '#991b1b',
    cursor: 'pointer',
  },
  editForm: {
    display: 'flex',
    gap: 6,
  },
  editInput: {
    flex: 1,
    padding: '3px 6px',
    fontSize: 12,
    borderRadius: 4,
    border: '1px solid #9ca3af',
  },
  srOnly: {
    position: 'absolute',
    width: 1,
    height: 1,
    overflow: 'hidden',
    clip: 'rect(0, 0, 0, 0)',
  },
};
