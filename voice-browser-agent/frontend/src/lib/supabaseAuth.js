/**
 * Lightweight Supabase Auth client for Chrome MV3 extension contexts.
 *
 * Uses VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY only.
 * Persists session in chrome.storage.local (trusted extension context only,
 * never exposed to webpage scripts or content scripts).
 */

const SUPABASE_URL = (
  (typeof import.meta !== 'undefined' && import.meta.env?.VITE_SUPABASE_URL) || ''
).replace(/\/+$/, '');

const SUPABASE_KEY =
  (typeof import.meta !== 'undefined' && import.meta.env?.VITE_SUPABASE_PUBLISHABLE_KEY) || '';

const SESSION_KEY = 'vba_supabase_session';

export function isAuthConfigured() {
  return Boolean(SUPABASE_URL && SUPABASE_KEY);
}

async function storageGet(key) {
  try {
    if (typeof chrome !== 'undefined' && chrome.storage?.local?.get) {
      const res = await chrome.storage.local.get(key);
      return res?.[key] ?? null;
    }
  } catch {
    // Fallback for jsdom tests
  }
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

async function storageSet(key, value) {
  try {
    if (typeof chrome !== 'undefined' && chrome.storage?.local?.set) {
      await chrome.storage.local.set({ [key]: value });
      return;
    }
  } catch {
    // Fallback for jsdom tests
  }
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore
  }
}

async function storageRemove(key) {
  try {
    if (typeof chrome !== 'undefined' && chrome.storage?.local?.remove) {
      await chrome.storage.local.remove(key);
      return;
    }
  } catch {
    // Fallback
  }
  try {
    window.localStorage.removeItem(key);
  } catch {
    // Ignore
  }
}

function notifyServiceWorkerAuth(token) {
  try {
    if (typeof chrome !== 'undefined' && chrome.runtime?.sendMessage) {
      chrome.runtime.sendMessage(
        token ? { type: 'AUTH_TOKEN_UPDATED', token } : { type: 'AUTH_SESSION_CLEARED' },
        () => { void chrome.runtime.lastError; }
      );
    }
  } catch {
    // Ignore outside extension runtime
  }
}

function normalizeSession(raw) {
  if (!raw || !raw.access_token) return null;
  const expiresAt = raw.expires_at
    ? Number(raw.expires_at)
    : Math.floor(Date.now() / 1000) + Number(raw.expires_in || 3600);
  return {
    access_token: raw.access_token,
    refresh_token: raw.refresh_token || '',
    expires_at: expiresAt,
    user: raw.user || null,
  };
}

async function authRequest(path, body, token = null) {
  if (!isAuthConfigured()) {
    throw new Error('Supabase Auth is not configured.');
  }
  const headers = {
    apikey: SUPABASE_KEY,
    'Content-Type': 'application/json',
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const resp = await fetch(`${SUPABASE_URL}/auth/v1${path}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const msg = data.error_description || data.msg || data.message || `Authentication failed (${resp.status}).`;
    throw new Error(msg);
  }
  return data;
}

export async function signUp(email, password, redirectTo = null) {
  const payload = { email, password };
  if (redirectTo) {
    payload.options = { emailRedirectTo: redirectTo };
  }
  const data = await authRequest('/signup', payload);
  const session = normalizeSession(data.session || data);
  if (session) {
    await storageSet(SESSION_KEY, session);
    notifyServiceWorkerAuth(session.access_token);
  }
  return {
    session,
    needsEmailConfirmation: !session,
    user: data.user || session?.user || null,
  };
}

export async function signInWithPassword(email, password) {
  const data = await authRequest('/token?grant_type=password', { email, password });
  const session = normalizeSession(data);
  if (!session) {
    throw new Error('Sign-in did not return an active session.');
  }
  await storageSet(SESSION_KEY, session);
  notifyServiceWorkerAuth(session.access_token);
  return session;
}

export async function refreshSession(refreshToken) {
  const data = await authRequest('/token?grant_type=refresh_token', { refresh_token: refreshToken });
  const session = normalizeSession(data);
  if (!session) {
    await storageRemove(SESSION_KEY);
    notifyServiceWorkerAuth(null);
    return null;
  }
  await storageSet(SESSION_KEY, session);
  notifyServiceWorkerAuth(session.access_token);
  return session;
}

export async function restoreSession() {
  const saved = await storageGet(SESSION_KEY);
  const session = normalizeSession(saved);
  if (!session) return null;
  const now = Math.floor(Date.now() / 1000);
  if (session.expires_at - now <= 60) {
    if (!session.refresh_token) {
      await storageRemove(SESSION_KEY);
      notifyServiceWorkerAuth(null);
      return null;
    }
    try {
      return await refreshSession(session.refresh_token);
    } catch {
      await storageRemove(SESSION_KEY);
      notifyServiceWorkerAuth(null);
      return null;
    }
  }
  notifyServiceWorkerAuth(session.access_token);
  return session;
}

export async function signOut(accessToken = null) {
  try {
    if (accessToken && isAuthConfigured()) {
      await authRequest('/logout', {}, accessToken);
    }
  } catch {
    // Always clear local session even if remote logout fails
  }
  await storageRemove(SESSION_KEY);
  notifyServiceWorkerAuth(null);
}
