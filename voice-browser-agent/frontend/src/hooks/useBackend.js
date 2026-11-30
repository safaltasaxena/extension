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
import { resolveBackendWsUrl } from '../lib/backendConfig.js';

export function isExtensionRuntime() {
  return typeof chrome !== 'undefined' && Boolean(chrome.runtime?.sendMessage);
}

export function useBackend() {
  const [connected, setConnected] = useState(false);
  const [connectionState, setConnectionState] = useState('connecting');
  const [activeTab, setActiveTab] = useState(null);
  const [lastEvent, setLastEvent] = useState(null);

  // Track whether the component is still mounted to avoid state updates on unmount.
  const mountedRef = useRef(true);
  const wsRef = useRef(null);

  // ---------------------------------------------------------------------------
  // Initial active-tab lookup and connection status
  // ---------------------------------------------------------------------------
  useEffect(() => {
    mountedRef.current = true;

    if (!isExtensionRuntime()) {
      // Web evaluation fallback (e.g. Docker Compose on http://localhost:3000)
      let reconnectTimer = null;
      let closedByUnmount = false;

      async function connectWebEval() {
        const wsUrl = await resolveBackendWsUrl();
        if (closedByUnmount || !mountedRef.current) return;
        setConnectionState('connecting');
        try {
          const ws = new WebSocket(wsUrl);
          wsRef.current = ws;
          ws.onopen = () => {
            if (!mountedRef.current) return;
            setConnected(true);
            setConnectionState('connected');
          };
          ws.onmessage = (ev) => {
            if (!mountedRef.current) return;
            try {
              const msg = JSON.parse(ev.data);
              if (msg.type === 'PONG') return;
              setLastEvent(msg);
            } catch {
              // Ignore non-JSON frames
            }
          };
          ws.onclose = () => {
            if (!mountedRef.current) return;
            setConnected(false);
            setConnectionState('disconnected');
            if (!closedByUnmount) {
              reconnectTimer = setTimeout(connectWebEval, 2000);
            }
          };
          ws.onerror = () => {
            // onclose handles reconnect
          };
        } catch {
          setConnected(false);
          setConnectionState('disconnected');
          if (!closedByUnmount) {
            reconnectTimer = setTimeout(connectWebEval, 2000);
          }
        }
      }

      setActiveTab({
        id: null,
        url: typeof window !== 'undefined' ? window.location.href : 'http://localhost:3000',
        title: 'Web Evaluation Mode (Extension not attached)',
      });
      connectWebEval();

      return () => {
        mountedRef.current = false;
        closedByUnmount = true;
        if (reconnectTimer) clearTimeout(reconnectTimer);
        if (wsRef.current) {
          try { wsRef.current.close(); } catch {}
        }
      };
    }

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
    if (isExtensionRuntime() && chrome.tabs && chrome.tabs.onActivated) {
      chrome.tabs.onActivated.addListener(handleTabActivated);
      return () => chrome.tabs.onActivated.removeListener(handleTabActivated);
    }
  }, []);

  // ---------------------------------------------------------------------------
  // Submit a command to the backend
  // ---------------------------------------------------------------------------

  /**
   * Sends a user command to the backend via the background service worker,
   * or directly over WebSocket in web evaluation mode.
   *
   * @param {string} text - The goal or command text from the user.
   */
  const submitCommand = useCallback((text, conversationId = null) => {
    const tab = activeTab || {};
    if (!isExtensionRuntime()) {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({
          type: 'SUBMIT_COMMAND',
          command: text,
          tabId: null,
          url: tab.url || '',
          title: tab.title || '',
          conversation_id: conversationId,
        }));
      }
      return;
    }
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
