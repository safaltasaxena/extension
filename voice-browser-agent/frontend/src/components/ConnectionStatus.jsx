/**
 * ConnectionStatus — displays the current backend connection state.
 *
 * Props:
 *   connected {boolean}  Whether the backend WebSocket is open.
 */
import React from 'react';

export function ConnectionStatus({ connected }) {
  return (
    <div style={styles.bar}>
      <span style={{ ...styles.dot, background: connected ? '#22c55e' : '#ef4444' }} />
      <span style={styles.label}>
        {connected ? 'Backend connected' : 'Backend disconnected — retrying…'}
      </span>
    </div>
  );
}

const styles = {
  bar: {
    display: 'flex',
    alignItems: 'center',
    gap: 6,
    padding: '6px 12px',
    background: '#fff',
    borderBottom: '1px solid #e5e7eb',
    fontSize: 12,
  },
  dot: {
    width: 8,
    height: 8,
    borderRadius: '50%',
    flexShrink: 0,
  },
  label: {
    color: '#6b7280',
  },
};
