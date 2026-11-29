/**
 * Content script bridge for the Voice Browser Agent.
 *
 * Responsibilities:
 * - Inject a one-time guard to prevent double-initialization.
 * - Listen for action requests from the background service worker.
 * - Return basic page metadata (URL, title) on request.
 * - Route OBSERVE, EXECUTE_ACTION and CANCEL_ACTIONS messages to the
 *   observation engine and action dispatcher.
 *
 * Adapted from kiki-group/kiki-oss (MIT) commit bfb415f.
 * Original: extension/content/content-script.js
 * Changes: removed Kiki overlay, chat window, wake-word, state machine,
 * and direct LLM interaction. Retained message routing pattern and
 * double-initialization guard. Added Phase 2 observation and action routing.
 *
 * Fix (Phase 2 bug): added boundary logs at each message handler so silent
 * failures are visible in the content-script console (DevTools → page console).
 */

(function () {
  'use strict';

  // Prevent double-injection if the content script is loaded more than once.
  if (window.__vbaInitialized) {
    console.debug('[VBA Bridge] already initialized — skipping re-init');
    return;
  }
  window.__vbaInitialized = true;

  // Namespace for shared content-script state (populated by other modules).
  window.__vba = window.__vba || {};

  /**
   * Handles messages sent from the background service worker.
   *
   * Message types handled:
   *   GET_PAGE_INFO    — returns the page URL and title
   *   PING             — simple connectivity check
   *   OBSERVE          — extract a full page observation snapshot
   *   EXECUTE_ACTION   — validate and execute a browser action
   *   CANCEL_ACTIONS   — cancel any in-progress action
   */
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (!msg || !msg.type) return false;

    console.debug('[VBA Bridge] received:', msg.type, 'on', location.hostname);

    switch (msg.type) {
      case 'GET_PAGE_INFO': {
        sendResponse({
          url: location.href,
          title: document.title,
          readyState: document.readyState,
        });
        return false;
      }

      case 'PING': {
        sendResponse({ ok: true });
        return false;
      }

      case 'OBSERVE': {
        // Verify the observation namespace is available (all scripts loaded).
        if (!window.__vba.observation) {
          const err = 'observation-engine.js not loaded or __vba.observation not set';
          console.error('[VBA Bridge] OBSERVE failed:', err);
          sendResponse({ ok: false, error: err });
          return false;
        }

        try {
          console.debug('[VBA Bridge] calling extractSnapshot()…');
          const snapshot = window.__vba.observation.extractSnapshot();
          console.debug('[VBA Bridge] OBSERVE ok — id:', snapshot.observationId,
            'elements:', snapshot.structured?.elements?.length);
          sendResponse({
            ok: true,
            observationId: snapshot.observationId,
            compact: snapshot.compact,
            structured: snapshot.structured,
          });
        } catch (err) {
          console.error('[VBA Bridge] OBSERVE exception:', err);
          sendResponse({ ok: false, error: err.message });
        }
        return false;
      }

      case 'EXECUTE_ACTION': {
        // Verify the dispatcher is available.
        if (!window.__vba.dispatcher) {
          const err = 'action-dispatch.js not loaded or __vba.dispatcher not set';
          console.error('[VBA Bridge] EXECUTE_ACTION failed:', err);
          sendResponse({ ok: false, status: 'failed', error: err });
          return false;
        }

        const action = msg.action;
        if (!action) {
          const err = 'No action object in EXECUTE_ACTION message';
          console.error('[VBA Bridge] EXECUTE_ACTION:', err);
          sendResponse({ ok: false, status: 'failed', error: err });
          return false;
        }

        console.debug('[VBA Bridge] EXECUTE_ACTION — action:', action.action,
          'ref:', action.ref);

        // Action execution is async (DOM settle wait), so return true
        // to keep the message channel open for async sendResponse.
        window.__vba.dispatcher.dispatchAction(action)
          .then(result => {
            console.debug('[VBA Bridge] EXECUTE_ACTION result:', result.status);
            sendResponse({ ok: result.status !== 'failed', ...result });
          })
          .catch(err => {
            console.error('[VBA Bridge] EXECUTE_ACTION exception:', err);
            sendResponse({ ok: false, status: 'failed', error: err.message });
          });
        return true; // keep the message channel open for async response
      }

      case 'CANCEL_ACTIONS': {
        if (window.__vba.dispatcher) {
          window.__vba.dispatcher.cancelAll();
          console.debug('[VBA Bridge] actions cancelled');
        }
        sendResponse({ ok: true });
        return false;
      }

      default:
        return false;
    }
  });

  console.debug('[VBA Bridge] initialized on', location.hostname,
    '| observation:', !!window.__vba.observation,
    '| dispatcher:', !!window.__vba.dispatcher);
})();
