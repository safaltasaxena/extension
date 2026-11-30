/**
 * AuthScreen — accessible email/password sign-in and registration UI.
 */
import React, { useState } from 'react';
import { signInWithPassword, signUp } from '../lib/supabaseAuth.js';

const CONFIRM_REDIRECT =
  (typeof import.meta !== 'undefined' && import.meta.env?.VITE_AUTH_REDIRECT_URL) || null;

export function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState('signin'); // 'signin' | 'signup'
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setNotice('');
    if (!email.trim() || !password) {
      setError('Please enter both your email and password.');
      return;
    }
    setLoading(true);
    try {
      if (mode === 'signin') {
        const session = await signInWithPassword(email.trim(), password);
        onAuthenticated(session);
      } else {
        const res = await signUp(email.trim(), password, CONFIRM_REDIRECT);
        if (res.session) {
          onAuthenticated(res.session);
        } else {
          setNotice(
            'Account created! Please check your email and click the confirmation link, then sign in.'
          );
          setMode('signin');
        }
      }
    } catch (err) {
      setError(err?.message || 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <main style={styles.container} aria-labelledby="auth-heading">
      <h1 id="auth-heading" style={styles.heading}>Voice Browser Agent</h1>
      <p style={styles.subtitle}>
        {mode === 'signin'
          ? 'Sign in to sync your conversations, verified task history, and preferences.'
          : 'Create an account to get started.'}
      </p>

      <form onSubmit={handleSubmit} style={styles.form} noValidate>
        <div style={styles.field}>
          <label htmlFor="auth-email" style={styles.label}>Email address</label>
          <input
            id="auth-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={loading}
            style={styles.input}
            placeholder="you@example.com"
          />
        </div>

        <div style={styles.field}>
          <label htmlFor="auth-password" style={styles.label}>Password</label>
          <input
            id="auth-password"
            type="password"
            autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
            required
            minLength={6}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={loading}
            style={styles.input}
            placeholder="Minimum 6 characters"
          />
        </div>

        {error && (
          <div role="alert" style={styles.error}>
            {error}
          </div>
        )}
        {notice && (
          <div role="status" aria-live="polite" style={styles.notice}>
            {notice}
          </div>
        )}

        <button type="submit" disabled={loading} aria-busy={loading} style={styles.submitBtn}>
          {loading
            ? (mode === 'signin' ? 'Signing in…' : 'Creating account…')
            : (mode === 'signin' ? 'Sign In' : 'Create Account')}
        </button>
      </form>

      <button
        type="button"
        onClick={() => {
          setError('');
          setNotice('');
          setMode((m) => (m === 'signin' ? 'signup' : 'signin'));
        }}
        style={styles.switchBtn}
      >
        {mode === 'signin'
          ? 'Need an account? Create one'
          : 'Already have an account? Sign in'}
      </button>
    </main>
  );
}

const styles = {
  container: {
    display: 'flex',
    flexDirection: 'column',
    gap: 12,
    padding: 20,
    maxWidth: 380,
    margin: '24px auto',
    fontFamily: 'system-ui, -apple-system, sans-serif',
  },
  heading: {
    margin: 0,
    fontSize: 18,
    fontWeight: 700,
    color: '#111827',
  },
  subtitle: {
    margin: 0,
    fontSize: 13,
    color: '#374151',
    lineHeight: 1.4,
  },
  form: {
    display: 'flex',
    flexDirection: 'column',
    gap: 10,
  },
  field: {
    display: 'flex',
    flexDirection: 'column',
    gap: 4,
  },
  label: {
    fontSize: 12,
    fontWeight: 600,
    color: '#1f2937',
  },
  input: {
    padding: '8px 10px',
    borderRadius: 6,
    border: '1px solid #9ca3af',
    fontSize: 13,
    color: '#111827',
    backgroundColor: '#ffffff',
  },
  error: {
    padding: '8px 10px',
    borderRadius: 6,
    backgroundColor: '#fef2f2',
    border: '1px solid #dc2626',
    color: '#991b1b',
    fontSize: 12,
  },
  notice: {
    padding: '8px 10px',
    borderRadius: 6,
    backgroundColor: '#eff6ff',
    border: '1px solid #2563eb',
    color: '#1e40af',
    fontSize: 12,
  },
  submitBtn: {
    padding: '9px 14px',
    borderRadius: 6,
    border: 'none',
    backgroundColor: '#1d4ed8',
    color: '#ffffff',
    fontWeight: 600,
    fontSize: 13,
    cursor: 'pointer',
  },
  switchBtn: {
    background: 'none',
    border: 'none',
    color: '#1d4ed8',
    fontSize: 12,
    fontWeight: 600,
    cursor: 'pointer',
    textAlign: 'left',
    padding: '4px 0',
  },
};
