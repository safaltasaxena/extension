import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import axe from 'axe-core';

import { AuthScreen } from './components/AuthScreen.jsx';
import { HistoryDrawer } from './components/HistoryDrawer.jsx';
import { MemorySettingsModal } from './components/MemorySettingsModal.jsx';
import { ConnectionStatus } from './components/ConnectionStatus.jsx';
import { AgentPanel } from './components/AgentPanel.jsx';
import { CommandInput } from './components/CommandInput.jsx';

async function expectNoAxeViolations(container) {
  const results = await axe.run(container, {
    rules: {
      // jsdom does not compute CSS layout/canvas for color contrast
      'color-contrast': { enabled: false },
    },
  });
  const criticalOrSerious = results.violations.filter(
    (v) => v.impact === 'critical' || v.impact === 'serious'
  );
  expect(criticalOrSerious).toEqual([]);
}

describe('Phase 4.5 Accessibility (axe-core + keyboard)', () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn();
    globalThis.chrome = {
      runtime: {
        sendMessage: vi.fn((_, cb) => cb && cb({ ok: true })),
        onMessage: { addListener: vi.fn(), removeListener: vi.fn() },
        lastError: null,
      },
      storage: { local: { get: vi.fn(async () => ({})) } },
    };
  });

  it('AuthScreen has zero critical/serious axe violations', async () => {
    const { container } = render(<AuthScreen onAuthenticated={vi.fn()} />);
    await expectNoAxeViolations(container);
    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/password/i)).toBeInTheDocument();
  });

  it('HistoryDrawer has zero critical/serious axe violations and closes on Escape', async () => {
    const onClose = vi.fn();
    const { container } = render(
      <HistoryDrawer
        open={true}
        conversations={[{ id: 'c1', title: 'Privacy check' }]}
        activeConversationId="c1"
        loading={false}
        onClose={onClose}
        onNewConversation={vi.fn()}
        onSelectConversation={vi.fn()}
        onRenameConversation={vi.fn()}
        onDeleteConversation={vi.fn()}
      />
    );
    await expectNoAxeViolations(container);
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('MemorySettingsModal has zero critical/serious axe violations and closes on Escape', async () => {
    const onClose = vi.fn();
    const { container } = render(
      <MemorySettingsModal
        open={true}
        memories={[{ id: 'm1', category: 'preference', content: 'Preferred country: India' }]}
        settings={{ memory_enabled: true, high_contrast: false, reduced_motion: false }}
        onClose={onClose}
        onUpdateSettings={vi.fn()}
        onEditMemory={vi.fn()}
        onDeleteMemory={vi.fn()}
        onClearAllMemories={vi.fn()}
      />
    );
    await expectNoAxeViolations(container);
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('ConnectionStatus exposes accessible live status for waking/auth_required/connected', async () => {
    const { container, rerender } = render(<ConnectionStatus connected={false} connectionState="waking" />);
    expect(screen.getByRole('status')).toHaveTextContent(/Server waking up/i);
    await expectNoAxeViolations(container);

    rerender(<ConnectionStatus connected={false} connectionState="auth_required" />);
    expect(screen.getByRole('status')).toHaveTextContent(/Authentication required/i);

    rerender(<ConnectionStatus connected={true} connectionState="connected" />);
    expect(screen.getByRole('status')).toHaveTextContent(/Backend connected/i);
  });

  it('AgentPanel approval state and CommandInput pass axe checks', async () => {
    const { container: cmdContainer } = render(<CommandInput onSubmit={vi.fn()} disabled={false} />);
    await expectNoAxeViolations(cmdContainer);

    const approvalEvent = {
      type: 'TASK_APPROVAL_REQUIRED',
      task_id: 't1',
      version: 1,
      status: 'waiting_for_approval',
      message: 'Confirm submit',
      payload: { approval: { action_type: 'submit', target: 'Submit button', reason: 'Submit form' } },
    };
    const { container: apContainer } = render(
      <AgentPanel lastEvent={approvalEvent} connected={true} />
    );
    await expectNoAxeViolations(apContainer);
  });

  it('AgentPanel recovers cleanly when backend restarts while task was running', async () => {
    globalThis.fetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({ task: null, events: [] }),
    }));
    const runningEvent = {
      type: 'TASK_RUNNING',
      task_id: 't-restart',
      version: 1,
      status: 'running',
      message: 'Working...',
    };
    const { rerender } = render(<AgentPanel lastEvent={runningEvent} connected={true} />);
    expect(screen.getByText('running')).toBeInTheDocument();

    // Simulate disconnect then reconnect after backend restart
    rerender(<AgentPanel lastEvent={runningEvent} connected={false} />);
    rerender(<AgentPanel lastEvent={runningEvent} connected={true} />);
    await vi.waitFor(() => {
      expect(screen.getByText('cancelled')).toBeInTheDocument();
    });
  });
});
