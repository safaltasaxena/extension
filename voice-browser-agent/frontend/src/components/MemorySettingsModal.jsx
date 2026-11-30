/**
 * MemorySettingsModal — accessible controls for long-term memory & accessibility settings.
 */
import React, { useEffect, useState } from 'react';

export function MemorySettingsModal({
  open,
  memories,
  settings,
  onClose,
  onUpdateSettings,
  onEditMemory,
  onDeleteMemory,
  onClearAllMemories,
}) {
  const [editingId, setEditingId] = useState(null);
  const [draftContent, setDraftContent] = useState('');

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e) {
      if (e.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const memoryEnabled = settings?.memory_enabled !== false;

  return (
    <section
      role="dialog"
      aria-modal="true"
      aria-labelledby="memory-settings-heading"
      style={styles.panel}
    >
      <div style={styles.header}>
        <h2 id="memory-settings-heading" style={styles.title}>Memory & Accessibility Settings</h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close memory and accessibility settings"
          style={styles.closeBtn}
        >
          Close
        </button>
      </div>

      <div style={styles.section}>
        <label style={styles.checkLabel}>
          <input
            type="checkbox"
            checked={memoryEnabled}
            onChange={(e) => onUpdateSettings({ memory_enabled: e.target.checked })}
          />
          <span>Enable optional long-term memory</span>
        </label>
        <p style={styles.helpText}>
          Disabling long-term memory stops saving or injecting preferences into new tasks.
          Existing saved memories and conversation history are kept until you delete them.
        </p>

        <label style={styles.checkLabel}>
          <input
            type="checkbox"
            checked={Boolean(settings?.high_contrast)}
            onChange={(e) => onUpdateSettings({ high_contrast: e.target.checked })}
          />
          <span>High contrast mode</span>
        </label>

        <label style={styles.checkLabel}>
          <input
            type="checkbox"
            checked={Boolean(settings?.reduced_motion)}
            onChange={(e) => onUpdateSettings({ reduced_motion: e.target.checked })}
          />
          <span>Reduced motion</span>
        </label>
      </div>

      <div style={styles.section}>
        <div style={styles.memHeader}>
          <h3 style={styles.subTitle}>Saved Memories ({memories.length})</h3>
          {memories.length > 0 && (
            <button
              type="button"
              onClick={onClearAllMemories}
              style={styles.dangerBtn}
            >
              Clear All Memories
            </button>
          )}
        </div>

        {memories.length === 0 ? (
          <p style={styles.helpText}>
            No saved memories yet. Say or type &quot;Remember that my preferred country is India&quot; to save one.
          </p>
        ) : (
          <ul style={styles.list} aria-label="Saved user memories">
            {memories.map((m) => (
              <li key={m.id} style={styles.item}>
                {editingId === m.id ? (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (draftContent.trim()) onEditMemory(m.id, draftContent.trim());
                      setEditingId(null);
                    }}
                    style={styles.editForm}
                  >
                    <label htmlFor={`mem-edit-${m.id}`} style={styles.srOnly}>
                      Edit memory content
                    </label>
                    <input
                      id={`mem-edit-${m.id}`}
                      value={draftContent}
                      onChange={(e) => setDraftContent(e.target.value)}
                      style={styles.editInput}
                      autoFocus
                    />
                    <button type="submit" style={styles.smallBtn}>Save</button>
                  </form>
                ) : (
                  <div style={styles.itemRow}>
                    <span style={styles.memText}>
                      <strong>{m.category}:</strong> {m.content}
                    </span>
                    <div style={styles.itemActions}>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(m.id);
                          setDraftContent(m.content || '');
                        }}
                        aria-label={`Edit memory ${m.content}`}
                        style={styles.smallBtn}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => onDeleteMemory(m.id)}
                        aria-label={`Delete memory ${m.content}`}
                        style={styles.dangerBtn}
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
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
    gap: 10,
    maxHeight: 280,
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
  subTitle: {
    margin: 0,
    fontSize: 12,
    fontWeight: 700,
    color: '#111827',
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
  section: {
    display: 'flex',
    flexDirection: 'column',
    gap: 6,
    borderTop: '1px solid #e5e7eb',
    paddingTop: 8,
  },
  checkLabel: {
    display: 'flex',
    alignItems: 'center',
    gap: 6,
    fontSize: 12,
    fontWeight: 600,
    color: '#111827',
    cursor: 'pointer',
  },
  helpText: {
    margin: 0,
    fontSize: 11,
    color: '#4b5563',
    lineHeight: 1.35,
  },
  memHeader: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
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
  itemRow: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: 6,
  },
  memText: {
    fontSize: 12,
    color: '#111827',
    flex: 1,
    wordBreak: 'break-word',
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
  dangerBtn: {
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
