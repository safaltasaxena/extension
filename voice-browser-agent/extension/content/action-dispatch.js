/**
 * Action dispatcher — receives action requests, validates, executes, and
 * waits for DOM settling before returning results.
 *
 * Adapted from kiki-group/kiki-oss (MIT) commit bfb415f.
 * Original: extension/content/action-dispatcher.js
 * Changes:
 *   - Namespace: __vba.dispatcher (was __kiki.dispatcher)
 *   - Added action schema validation (typed action contract)
 *   - Added observation ID staleness check
 *   - Added cancellation token support
 *   - References __vba.executors and __vba.observation
 *
 * License: MIT — Copyright (c) 2025-2026 Kiki Contributors
 */

(function () {
  'use strict';

  let cancelled = false;

  /** Valid action types and their required/optional parameters. */
  const ACTION_SCHEMA = {
    OBSERVE:         { params: [] },
    CLICK:           { params: [], requiresRef: true },
    FILL:            { params: ['value'], requiresRef: true },
    SELECT:          { params: ['value'], requiresRef: true },
    CHECK:           { params: [], requiresRef: true },
    UNCHECK:         { params: [], requiresRef: true },
    SCROLL:          { params: ['direction', 'amount'] },
    PRESS_KEY:       { params: ['key', 'ctrl', 'shift', 'alt', 'meta'] },
    NAVIGATE:        { params: ['url'] },
    SWITCH_TAB:      { params: ['tabId'] },
    WAIT_FOR_STATE:  { params: ['selector', 'text', 'timeout'] },
    EXTRACT:         { params: [], requiresRef: true },
    FIND_ELEMENTS:   { params: ['query'] },
    READ_PAGE:       { params: ['query'] },
    GET_LINKS:       { params: ['query'] },
    GO_BACK:         { params: [] },
  };

  /**
   * Validates and dispatches a single action.
   *
   * @param {object} action - { action, ref, observationId, params }
   * @returns {object} - { status, result?, error?, observation? }
   */
  async function dispatchAction(action) {
    cancelled = false;

    // Validate action type
    if (!action?.action) {
      return { status: 'failed', error: 'No action type specified' };
    }
    const actionType = action.action.toUpperCase();
    const schema = ACTION_SCHEMA[actionType];
    if (!schema) {
      return { status: 'unsupported', error: 'Unknown action type: ' + action.action };
    }

    // OBSERVE is special: just extract and return
    if (actionType === 'OBSERVE') {
      const snapshot = window.__vba.observation.extractSnapshot();
      return { status: 'observed', observation: snapshot };
    }

    // SWITCH_TAB is handled by the background service worker, not the content script
    if (actionType === 'SWITCH_TAB') {
      return { status: 'unsupported', error: 'SWITCH_TAB must be handled by the service worker' };
    }

    // Validate observation staleness for element-targeted actions
    if (schema.requiresRef) {
      if (action.ref == null) {
        return { status: 'failed', error: 'Element ref is required for ' + actionType };
      }
      if (action.observationId && action.observationId !== window.__vba.observation.getObservationId()) {
        return { status: 'stale', error: 'Observation ID mismatch — page may have changed. Re-observe first.' };
      }
      // Check the element still exists in the map
      const el = window.__vba.observation.getElementByRef(action.ref);
      if (!el) {
        return { status: 'stale', error: 'Element ref ' + action.ref + ' not found in current observation' };
      }
      if (!el.isConnected) {
        return { status: 'stale', error: 'Element ref ' + action.ref + ' is detached from the DOM' };
      }
    }

    // Map action type to executor name
    const executorName = actionType.toLowerCase();
    const executor = window.__vba.executors[executorName];
    if (!executor) {
      return { status: 'unsupported', error: 'No executor for action: ' + actionType };
    }

    try {
      // Baseline before dispatch for effect detection (adapted from nanobrowser evidence.ts, Apache-2.0).
      const urlBefore = location.href;
      const activeBefore = document.activeElement;
      const textBefore = document.body?.innerText || '';
      let preMutations = 0;
      const preObserver = new MutationObserver((muts) => { preMutations += muts.length; });
      if (document.body) {
        preObserver.observe(document.body, { childList: true, subtree: true, attributes: true, characterData: true });
      }

      let result = await Promise.resolve(executor(action.ref, action.params));

      if (cancelled) { preObserver.disconnect(); return { status: 'cancelled', error: 'Action was cancelled' }; }
      if (!result.ok) { preObserver.disconnect(); return { status: 'failed', error: result.error || 'Action failed' }; }

      // For navigation actions, don't wait for DOM settle in the departing document.
      if (result.navigating || result.openNewTabUrl) {
        preObserver.disconnect();
        return { status: 'executed', result: { navigating: true, openNewTabUrl: result.openNewTabUrl || null }, effect: { verdict: 'changed', signals: ['navigation'] } };
      }

      // Read-only discovery/reading tools do not mutate DOM — return immediately without settle wait.
      if (actionType === 'FIND_ELEMENTS' || actionType === 'READ_PAGE' || actionType === 'GET_LINKS' || actionType === 'EXTRACT') {
        preObserver.disconnect();
        return {
          status: 'observed',
          result: result.data || {},
          effect: { verdict: 'changed', signals: ['read_result'] },
        };
      }

      // Adaptive DOM settle (1500ms cap, 150ms quiet window; adapted from nanobrowser evidence.ts).
      const settleStats = await waitForDOMSettled(1500, 150);
      preObserver.disconnect();
      if (cancelled) return { status: 'cancelled', error: 'Action was cancelled during settle' };

      const totalMutations = preMutations + (settleStats?.mutations || 0);
      const urlChanged = location.href !== urlBefore;
      const focusChanged = document.activeElement !== activeBefore;

      // Extract a fresh observation after the action
      const freshObs = window.__vba.observation.extractSnapshot();

      // Build verification & effect data
      let verification = null;
      const signals = [];
      if (urlChanged) signals.push('url_changed');
      if (totalMutations > 0) signals.push('dom_mutated:' + totalMutations);
      if (focusChanged) signals.push('focus_changed');

      if (schema.requiresRef && action.ref) {
        let addedText = '';
        if (actionType === 'CLICK' && totalMutations > 0 && document.body?.innerText) {
          const prevLines = new Set(textBefore.split('\n').map((l) => l.trim()).filter(Boolean));
          const newLines = document.body.innerText.split('\n').map((l) => l.trim()).filter((l) => l && !prevLines.has(l));
          if (newLines.length > 0) addedText = newLines.slice(0, 3).join(' | ').slice(0, 150);
        }
        verification = buildVerification(actionType, action, freshObs, { urlChanged, totalMutations, focusChanged, addedText });
      }

      const effectVerdict =
        (verification && verification.verified === false && signals.length === 0) ||
        (actionType === 'CLICK' && signals.length === 0)
          ? 'none'
          : 'changed';

      return {
        status: 'verified',
        result: result.data || {},
        observation: freshObs,
        verification,
        effect: { verdict: effectVerdict, signals },
      };
    } catch (err) {
      return { status: 'failed', error: err.message };
    }
  }

  /**
   * Builds verification data comparing the action intent to the post-action state.
   */
  function buildVerification(actionType, action, obs, effectInfo) {
    const el = window.__vba.observation.getElementByRef(action.ref);
    if (!el) return { verified: false, reason: 'Element no longer in DOM' };

    const v = { verified: false };

    switch (actionType) {
      case 'FILL': {
        const actual = el.value;
        const expected = action.params?.value ?? '';
        v.verified = actual === expected;
        v.actual = actual;
        v.expected = expected;
        break;
      }
      case 'CHECK': {
        v.verified = el.checked === true;
        v.actual = el.checked;
        v.detail = el.checked ? 'checked' : 'unchecked';
        break;
      }
      case 'UNCHECK': {
        v.verified = el.checked === false;
        v.actual = el.checked;
        v.detail = el.checked ? 'checked' : 'unchecked';
        break;
      }
      case 'SELECT': {
        const selOpt = el.options?.[el.selectedIndex];
        const expected = (action.params?.value ?? '').toLowerCase();
        const actualText = selOpt?.textContent?.trim().toLowerCase() || '';
        const actualVal = el.value?.toLowerCase() || '';
        v.verified = actualText.includes(expected) || actualVal.includes(expected);
        v.actual = selOpt?.textContent?.trim() || el.value;
        v.expected = action.params?.value;
        break;
      }
      case 'CLICK': {
        const changed = !!(effectInfo?.urlChanged || effectInfo?.totalMutations > 0 || effectInfo?.focusChanged);
        v.verified = changed;
        v.detail = effectInfo?.addedText
          ? `Click updated page: ${effectInfo.addedText}`
          : (changed ? 'Click produced DOM/URL/focus change' : 'Click dispatched; no DOM/URL/focus change detected');
        v.note = v.detail;
        break;
      }
      default:
        v.verified = true;
    }

    return v;
  }

  /** Cancels the current action. */
  function cancelAll() {
    cancelled = true;
  }

  /* ── DOM settle detection (from kiki-oss) ── */

  function waitForDOMSettled(timeoutMs, quietMs) {
    timeoutMs = timeoutMs || 3000;
    quietMs = quietMs || 300;

    return new Promise(function (resolve) {
      var timer = null;
      var settled = false;
      var mutationCount = 0;

      function done() {
        if (settled) return;
        settled = true;
        observer.disconnect();
        resolve({ mutations: mutationCount });
      }

      var observer = new MutationObserver(function (mutations) {
        mutationCount += mutations.length;
        if (timer) clearTimeout(timer);
        if (mutationCount > 500) { done(); return; }
        timer = setTimeout(done, quietMs);
      });

      observer.observe(document.body, {
        childList: true, subtree: true,
        attributes: true, characterData: true,
      });

      timer = setTimeout(done, quietMs);
      setTimeout(done, timeoutMs);
    });
  }

  /* ── Export ── */

  window.__vba = window.__vba || {};
  window.__vba.dispatcher = { dispatchAction, cancelAll };
  window.__vba.waitForDOMSettled = waitForDOMSettled;
})();
