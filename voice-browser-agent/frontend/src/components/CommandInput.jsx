/**
 * CommandInput — text area and submit button for user commands.
 *
 * The input supports ordinary keyboard entry and receives dictated text
 * from system-level tools such as Wispr Flow (which injects text into the
 * focused input field via the OS).
 *
 * The user explicitly submits via the Send button or Ctrl+Enter.
 * Text is never auto-submitted on input events to avoid executing
 * partially dictated content.
 *
 * Props:
 *   onSubmit(text)  {function}  Called when the user submits a command.
 *   disabled        {boolean}   Disables the input (e.g. while disconnected).
 */
import React, { useState, useRef } from 'react';

export function CommandInput({ onSubmit, disabled }) {
  const [text, setText] = useState('');
  const textareaRef = useRef(null);

  /** Submits the current text if non-empty, then clears the field. */
  function handleSubmit() {
    const trimmed = text.trim();
    if (!trimmed) return;
    onSubmit(trimmed);
    setText('');
  }

  /** Submits on Enter (without Shift) or Ctrl+Enter; Shift+Enter inserts a newline. */
  function handleKeyDown(e) {
    if (e.nativeEvent?.isComposing || e.isComposing) return;
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!disabled) {
        handleSubmit();
      }
    }
  }

  return (
    <div style={styles.container}>
      <textarea
        ref={textareaRef}
        style={styles.textarea}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={
          disabled
            ? 'Waiting for backend connection…'
            : 'Enter a goal (Enter to send, Shift+Enter for newline)\nWispr Flow: speak into this field'
        }
        disabled={disabled}
        rows={3}
        aria-label="Command input"
      />
      <button
        style={{ ...styles.button, opacity: disabled || !text.trim() ? 0.5 : 1 }}
        onClick={handleSubmit}
        disabled={disabled || !text.trim()}
        aria-label="Send command"
      >
        Send
      </button>
    </div>
  );
}

const styles = {
  container: {
    display: 'flex',
    flexDirection: 'column',
    gap: 6,
    padding: '8px 12px',
    borderTop: '1px solid #e5e7eb',
    background: '#fff',
  },
  textarea: {
    width: '100%',
    padding: '6px 8px',
    border: '1px solid #d1d5db',
    borderRadius: 6,
    resize: 'vertical',
    lineHeight: 1.5,
    outline: 'none',
  },
  button: {
    alignSelf: 'flex-end',
    padding: '6px 20px',
    background: '#2563eb',
    color: '#fff',
    border: 'none',
    borderRadius: 6,
    fontWeight: 600,
    transition: 'opacity 0.1s',
  },
};
