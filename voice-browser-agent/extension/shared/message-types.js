/**
 * Shared message type constants for the Voice Browser Agent extension.
 *
 * Used by the background service worker, content bridge, and side panel
 * to ensure consistent message type strings across all extension contexts.
 *
 * Keep this file free of business logic — constants only.
 */

const MessageTypes = Object.freeze({
  // Side panel → background
  SUBMIT_COMMAND: 'SUBMIT_COMMAND',
  GET_ACTIVE_TAB: 'GET_ACTIVE_TAB',
  SET_ACTIVE_TAB: 'SET_ACTIVE_TAB',
  PING: 'PING',

  // Background → side panel (via broadcastToSidePanel)
  CONNECTION_STATUS: 'CONNECTION_STATUS',
  TASK_EVENT: 'TASK_EVENT',

  // Content bridge — Phase 1
  GET_PAGE_INFO: 'GET_PAGE_INFO',

  // Phase 2: Observation and action execution
  OBSERVE: 'OBSERVE',
  OBSERVE_RESULT: 'OBSERVE_RESULT',
  EXECUTE_ACTION: 'EXECUTE_ACTION',
  ACTION_RESULT: 'ACTION_RESULT',
  CANCEL_ACTIONS: 'CANCEL_ACTIONS',

  // Phase 2: Backend ↔ extension (via WebSocket)
  REQUEST_OBSERVATION: 'REQUEST_OBSERVATION',
  OBSERVATION_RESPONSE: 'OBSERVATION_RESPONSE',
  REQUEST_ACTION: 'REQUEST_ACTION',
  ACTION_RESPONSE: 'ACTION_RESPONSE',

  // Phase 2: Diagnostic (side panel → background → content)
  DIAG_OBSERVE: 'DIAG_OBSERVE',
  DIAG_EXECUTE: 'DIAG_EXECUTE',
  DIAG_RESULT: 'DIAG_RESULT',

  // Phase 3: Agent loop messages (backend → service worker → content script)
  AGENT_OBSERVE: 'AGENT_OBSERVE',
  AGENT_EXECUTE: 'AGENT_EXECUTE',
  // Phase 3: Side panel control
  TASK_MESSAGE: 'TASK_MESSAGE',
  TASK_PAUSE: 'TASK_PAUSE',
  TASK_RESUME: 'TASK_RESUME',
  TASK_CANCEL: 'TASK_CANCEL',
  TASK_APPROVAL: 'TASK_APPROVAL',
  GET_CONNECTION_STATUS: 'GET_CONNECTION_STATUS',
});
