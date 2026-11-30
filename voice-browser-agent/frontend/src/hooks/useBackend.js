/**
 * useBackend — React hook that manages the WebSocket connection
 * to the FastAPI backend via the Chrome extension background service worker.
 *
 * The side panel cannot open a WebSocket directly because it runs as an
 * extension page and routing must go through the background worker.
 * This hook listens to chrome.runtime.onMessage for backend events
 * and sends commands through chrome.runtime.sendMessage.
 *
 * Fix (reconnection bug): on mount, send GET_CONNECTION_STATUS to get the
 * current WS state immediately. Previously, the hook only listened for future
 * CONNECTION_STATUS broadcasts, so if the WebSocket was already open when the
 * side panel mounted (e.g. after close-reopen), it would never receive a
 * connected=true broadcast and would stay stuck on "disconnected".
 *
 * Returns:
 *   connected   {boolean}  Whether the backend WebSocket is open.
 *   activeTab   {object}   Current tab: { id, url, title } or null.
 *   submitCommand(text)    Sends a command to the backend.
 *   lastEvent   {object}   Most recent backend event message.
 */
import { useState, useEffect, useCallback, useRef } from 'react';

export function useBackend() {
  const [connected, setConnected] = useState(false);
  const [connectionState, setConnectionState] = useState('connecting');
  const [activeTab, setActiveTab] = useState(null);
  const [lastEvent, setLastEvent] = useState(null);

  // Track whether the component is still mounted to avoid state updates on unmount.
  const mountedRef = useRef(true);

  // ---------------------------------------------------------------------------
  // Initial active-tab lookup and connection status
  // ---------------------------------------------------------------------------
  useEffect(() => {
    mountedRef.current = true;

    // Ask the background worker for the currently active tab.
    chrome.runtime.sendMessage({ type: 'GET_ACTIVE_TAB' }, (response) => {
      if (!mountedRef.current) return;
      if (chrome.runtime.lastError) return; // extension context may not be ready
      if (response && response.tab) setActiveTab(response.tab);
    });

    // Listen for future CONNECTION_STATUS broadcasts (WS open/close events).
    function handleMessage(msg) {
      if (!mountedRef.current) return;
      if (!msg || !msg.type) return;

      if (msg.type === 'CONNECTION_STATUS') {
        setConnected(!!msg.connected);
        setConnectionState(msg.connectionState || (msg.connected ? 'connected' : 'disconnected'));
        return;
      }

      // All other message types are backend task events.
      setLastEvent(msg);
    }

    chrome.runtime.onMessage.addListener(handleMessage);

    // -------------------------------------------------------------------------
    // Fix: actively query the CURRENT WS state on mount.
    //
    // The service worker broadcasts CONNECTION_STATUS only on WebSocket
    // open/close events. If the side panel is closed and reopened while the
    // WebSocket is already open, the new panel instance never receives the
    // broadcast and stays stuck on connected=false.
    //
    // GET_CONNECTION_STATUS returns the live readyState synchronously so the
    // panel initialises with the correct state on every mount.
    // -------------------------------------------------------------------------
    chrome.runtime.sendMessage({ type: 'GET_CONNECTION_STATUS' }, (response) => {
      if (!mountedRef.current) return;
      if (chrome.runtime.lastError) return;
      if (response && typeof response.connected === 'boolean') {
        setConnected(response.connected);
        setConnectionState(response.connected ? 'connected' : 'disconnected');
      }
    });

    return () => {
      mountedRef.current = false;
      chrome.runtime.onMessage.removeListener(handleMessage);
    };
  }, []);

  // ---------------------------------------------------------------------------
  // Active-tab updates on tab focus changes
  // ---------------------------------------------------------------------------
  useEffect(() => {
    function handleTabActivated() {
      chrome.runtime.sendMessage({ type: 'GET_ACTIVE_TAB' }, (response) => {
        if (!mountedRef.current) return;
        if (chrome.runtime.lastError) return;
        if (response && response.tab) setActiveTab(response.tab);
      });
    }

    // chrome.tabs is available in extension pages (side panel).
    if (chrome.tabs && chrome.tabs.onActivated) {
      chrome.tabs.onActivated.addListener(handleTabActivated);
      return () => chrome.tabs.onActivated.removeListener(handleTabActivated);
    }
  }, []);

  // ---------------------------------------------------------------------------
  // Submit a command to the backend
  // ---------------------------------------------------------------------------

  /**
   * Sends a user command to the backend via the background service worker.
   * Records the active tab at the time of submission.
   *
   * @param {string} text - The goal or command text from the user.
   */
  const submitCommand = useCallback((text, conversationId = null) => {
    const tab = activeTab || {};
    chrome.runtime.sendMessage({
      type: 'SUBMIT_COMMAND',
      command: text,
      tabId: tab.id || null,
      url: tab.url || '',
      title: tab.title || '',
      conversationId,
    }, (response) => {
      if (chrome.runtime.lastError) {
        console.warn('[VBA] submitCommand failed:', chrome.runtime.lastError);
      }
    });
  }, [activeTab]);

  return { connected, connectionState, activeTab, submitCommand, lastEvent };
}
