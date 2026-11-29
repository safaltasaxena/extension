/**
 * TabInfo — shows the browser tab currently associated with the agent session.
 *
 * Props:
 *   tab {object|null}  Tab metadata: { id, url, title } or null.
 */
import React from 'react';

export function TabInfo({ tab }) {
  if (!tab) {
    return (
      <div style={styles.container}>
        <span style={styles.label}>No active tab detected</span>
      </div>
    );
  }

  // Truncate long URLs for display.
  const displayUrl = tab.url ? tab.url.replace(/^https?:\/\//, '').slice(0, 50) : '—';

  return (
    <div style={styles.container}>
      <div style={styles.title}>{tab.title || '(no title)'}</div>
      <div style={styles.url}>{displayUrl}</div>
    </div>
  );
}

const styles = {
  container: {
    padding: '6px 12px',
    background: '#f1f5f9',
    borderBottom: '1px solid #e5e7eb',
  },
  title: {
    fontWeight: 600,
    fontSize: 13,
    overflow: 'hidden',
    textOverflow: 'ellipsis',
    whiteSpace: 'nowrap',
  },
  url: {
    fontSize: 11,
    color: '#6b7280',
    overflow: 'hidden',
    textOverflow: 'ellipsis',
    whiteSpace: 'nowrap',
  },
};
