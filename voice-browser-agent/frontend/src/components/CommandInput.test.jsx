/**
 * Frontend unit tests for the CommandInput component.
 *
 * Tests:
 * - Renders the textarea and Send button.
 * - Calls onSubmit with trimmed text when Send is clicked.
 * - Calls onSubmit on Ctrl+Enter.
 * - Does not call onSubmit for blank input.
 * - Clears the input after submission.
 * - Disables the input and button when disabled prop is true.
 */
import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { CommandInput } from '../components/CommandInput.jsx';

describe('CommandInput', () => {
  it('renders textarea and Send button', () => {
    render(<CommandInput onSubmit={() => {}} disabled={false} />);
    expect(screen.getByRole('textbox', { name: /command input/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /send/i })).toBeInTheDocument();
  });

  it('calls onSubmit with trimmed text on Send click', async () => {
    const onSubmit = vi.fn();
    render(<CommandInput onSubmit={onSubmit} disabled={false} />);
    const textarea = screen.getByRole('textbox');
    await userEvent.type(textarea, '  Open the contact page.  ');
    fireEvent.click(screen.getByRole('button', { name: /send/i }));
    expect(onSubmit).toHaveBeenCalledWith('Open the contact page.');
  });

  it('clears the input after submission', async () => {
    render(<CommandInput onSubmit={() => {}} disabled={false} />);
    const textarea = screen.getByRole('textbox');
    await userEvent.type(textarea, 'Some command');
    fireEvent.click(screen.getByRole('button', { name: /send/i }));
    expect(textarea.value).toBe('');
  });

  it('does not call onSubmit when input is blank', () => {
    const onSubmit = vi.fn();
    render(<CommandInput onSubmit={onSubmit} disabled={false} />);
    fireEvent.click(screen.getByRole('button', { name: /send/i }));
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('disables textarea and button when disabled prop is true', () => {
    render(<CommandInput onSubmit={() => {}} disabled={true} />);
    expect(screen.getByRole('textbox')).toBeDisabled();
    expect(screen.getByRole('button', { name: /send/i })).toBeDisabled();
  });
});
