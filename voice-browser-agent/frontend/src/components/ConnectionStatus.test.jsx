/**
 * Frontend unit tests for the ConnectionStatus component.
 *
 * Tests:
 * - Shows 'connected' state correctly.
 * - Shows 'disconnected' state correctly.
 */
import React from 'react';
import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { ConnectionStatus } from '../components/ConnectionStatus.jsx';

describe('ConnectionStatus', () => {
  it('shows connected message when connected is true', () => {
    render(<ConnectionStatus connected={true} />);
    expect(screen.getByText(/backend connected/i)).toBeInTheDocument();
  });

  it('shows disconnected message when connected is false', () => {
    render(<ConnectionStatus connected={false} />);
    expect(screen.getByText(/backend disconnected/i)).toBeInTheDocument();
  });
});
