/**
 * ConversationPanel — scrollable display of conversation messages and task events.
 *
 * Shows user commands, agent responses, task status updates, and connection
 * notices. Each entry is timestamped.
 *
 * Props:
 *   entries {Array}  List of { type, text, timestamp } objects.
 */
import React, { useEffect, useRef } from 'react';

function renderInlineBold(text) {
  const parts = String(text).split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4
      ? <strong key={idx}>{part.slice(2, -2)}</strong>
      : part
  );
}

/**
 * Pure React JSX markdown-lite renderer (no dangerouslySetInnerHTML — XSS-safe).
 * Supports headings (#/##/###), bullet/numbered lists, pipe tables, and plain lines.
 */
function StructuredAnswer({ text }) {
  const lines = String(text || '').split('\n');
  const blocks = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // Pipe table block
    if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
      const tableLines = [];
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        const t = lines[i].trim();
        if (!/^\|[\s:-]+\|$/.test(t.replace(/\|/g, '|').replace(/[^|:\-\s]/g, 'x'))) {
          tableLines.push(t.slice(1, -1).split('|').map((c) => c.trim()));
        }
        i++;
      }
      if (tableLines.length > 0) {
        const [head, ...rows] = tableLines;
        blocks.push(
          <table key={blocks.length} style={{ borderCollapse: 'collapse', width: '100%', fontSize: 12, margin: '4px 0' }}>
            <thead>
              <tr>
                {head.map((h, ci) => (
                  <th key={ci} style={{ border: '1px solid #d1d5db', padding: '3px 6px', textAlign: 'left', background: '#f3f4f6' }}>
                    {renderInlineBold(h)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, ri) => (
                <tr key={ri}>
                  {r.map((c, ci) => (
                    <td key={ci} style={{ border: '1px solid #e5e7eb', padding: '3px 6px' }}>
                      {renderInlineBold(c)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        );
      }
      continue;
    }

    // Heading (#, ##, ###)
    const hMatch = trimmed.match(/^(#{1,3})\s+(.+)$/);
    if (hMatch) {
      const level = hMatch[1].length;
      blocks.push(
        <div key={blocks.length} style={{ fontWeight: 700, fontSize: level === 1 ? 14 : 13, marginTop: 6, marginBottom: 2, color: '#111827' }}>
          {renderInlineBold(hMatch[2])}
        </div>
      );
      i++;
      continue;
    }

    // Bullet or numbered list item
    if (/^[-*•]\s+/.test(trimmed) || /^\d+\.\s+/.test(trimmed)) {
      blocks.push(
        <div key={blocks.length} style={{ paddingLeft: 12, marginBottom: 2 }}>
          {renderInlineBold(trimmed)}
        </div>
      );
      i++;
      continue;
    }

    blocks.push(
      <div key={blocks.length} style={{ marginBottom: 2 }}>
        {renderInlineBold(line)}
      </div>
    );
    i++;
  }

  return <div>{blocks}</div>;
}

export function ConversationPanel({ entries }) {
  const bottomRef = useRef(null);

  // Scroll to bottom whenever entries change.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [entries]);

  if (entries.length === 0) {
    return (
      <div style={{ ...styles.panel, ...styles.empty }}>
        <span>No conversation yet. Enter a command above.</span>
      </div>
    );
  }

  return (
    <div style={styles.panel}>
      {entries.map((entry, i) => (
        <div key={i} style={{ ...styles.entry, ...roleStyle(entry.type) }}>
          <div style={styles.meta}>
            <span style={styles.role}>{entry.type}</span>
            <span style={styles.timestamp}>{formatTime(entry.timestamp)}</span>
          </div>
          <div style={styles.text}>
            {entry.type === 'agent' ? <StructuredAnswer text={entry.text} /> : entry.text}
          </div>
        </div>
      ))}
      <div ref={bottomRef} />
    </div>
  );
}

/** Returns inline style overrides based on the entry type. */
function roleStyle(type) {
  switch (type) {
    case 'user':    return { borderLeft: '3px solid #2563eb' };
    case 'agent':   return { borderLeft: '3px solid #16a34a' };
    case 'status':  return { borderLeft: '3px solid #9ca3af', opacity: 0.8 };
    case 'error':   return { borderLeft: '3px solid #ef4444' };
    default:        return { borderLeft: '3px solid #e5e7eb' };
  }
}

/** Formats a Date object as HH:MM:SS. */
function formatTime(date) {
  if (!date) return '';
  return date.toLocaleTimeString([], { hour12: false });
}

const styles = {
  panel: {
    flex: 1,
    overflowY: 'auto',
    padding: '8px 0',
    display: 'flex',
    flexDirection: 'column',
    gap: 2,
  },
  empty: {
    justifyContent: 'center',
    alignItems: 'center',
    color: '#9ca3af',
    fontSize: 13,
  },
  entry: {
    padding: '6px 12px 6px 10px',
    background: '#fff',
    marginBottom: 2,
  },
  meta: {
    display: 'flex',
    justifyContent: 'space-between',
    marginBottom: 2,
  },
  role: {
    fontSize: 11,
    fontWeight: 700,
    textTransform: 'uppercase',
    color: '#6b7280',
    letterSpacing: '0.05em',
  },
  timestamp: {
    fontSize: 10,
    color: '#9ca3af',
  },
  text: {
    fontSize: 13,
    whiteSpace: 'pre-wrap',
    wordBreak: 'break-word',
  },
};
