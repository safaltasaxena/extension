/**
 * ConnectionStatus — displays the current backend connection state.
 *
 * Props:
 *   connected {boolean}  Whether the backend WebSocket is open.
 */
import React from 'react';

export function ConnectionStatus({ connected, connectionState = null }) {
  let label = connected ? 'Backend connected' : 'Backend disconnected — retrying…';
  let symbol = connected ? '●' : '○';
  let dotColor = connected ? '#16a34a' : '#dc2626';
  if (!connected && connectionState === 'waking') {
    label = 'Server waking up — retrying…';
    symbol = '◐';
    dotColor = '#d97706';
  } else if (!connected && connectionState === 'auth_required') {
    label = 'Authentication required — please sign in.';
    symbol = '⚠';
    dotColor = '#d97706';
  }
  return (
    <div style={styles.bar} role="status" aria-live="polite">
      <span aria-hidden="true" style={{ ...styles.dot, background: dotColor }}>{symbol}</span>
      <span style={styles.label}>{label}</span>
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
    width: 10,
    height: 10,
    borderRadius: '50%',
    flexShrink: 0,
    fontSize: 8,
    lineHeight: '10px',
    textAlign: 'center',
    color: '#ffffff',
  },
  label: {
    color: '#374151',
    fontWeight: 500,
  },
};
