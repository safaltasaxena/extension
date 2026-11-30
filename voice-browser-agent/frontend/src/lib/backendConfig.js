/**
 * Shared backend URL and authenticated fetch helpers for the Chrome side panel.
 */

export const DEFAULT_BACKEND_WS =
  (typeof import.meta !== 'undefined' && import.meta.env?.VITE_BACKEND_WS_URL) ||
  'ws://127.0.0.1:8000/ws';

export async function resolveBackendWsUrl() {
  try {
    if (typeof chrome !== 'undefined' && chrome.storage?.local?.get) {
      const data = await chrome.storage.local.get('backendWsUrl');
      if (data?.backendWsUrl) return data.backendWsUrl;
    }
  } catch {
    // Fallback for unit tests
  }
  return DEFAULT_BACKEND_WS;
}

export async function resolveBackendHttpUrl() {
  const wsUrl = await resolveBackendWsUrl();
  return wsUrl
    .replace(/^wss:/i, 'https:')
    .replace(/^ws:/i, 'http:')
    .replace(/\/ws\/?$/i, '');
}

export async function authFetch(path, options = {}, accessToken = null) {
  const baseUrl = await resolveBackendHttpUrl();
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };
  if (accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  }
  return fetch(`${baseUrl}${path}`, {
    ...options,
    headers,
  });
}
