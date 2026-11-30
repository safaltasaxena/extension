# Security Architecture & Threat Model

## 1. Authentication & Account Isolation

- **Supabase Auth (`frontend/src/lib/supabaseAuth.js`, `backend/app/auth/supabase_auth.py`):**
  - Users authenticate via email/password against Supabase Auth. Sessions are stored in `chrome.storage.local` (trusted extension context only, never exposed to webpage scripts or content scripts) and refreshed automatically before expiry.
  - Backend validates JWT claims (`iss`, `aud="authenticated"`, `exp`, UUID `sub`) and verifies active sessions against `${SUPABASE_URL}/auth/v1/user` (30s bounded cache, never exceeding token `exp`).
  - Client-supplied `user_id` values are never trusted; ownership always derives from the verified JWT `sub` claim.
  - `ENV=production` / `RENDER=true` forbids `MOCK_LLM=1` and `AUTH_MODE=disabled` at startup.
- **WebSocket Authentication (`backend/app/api/ws.py`, `connection_manager.py`):**
  - Requires an initial `{ "type": "AUTH", "token": "<jwt>" }` frame within `10s` (closes with `4401` on missing/invalid/expired auth or pre-auth commands). Supports `{ "type": "AUTH_REFRESH" }` without dropping active sessions.
  - `UserScopedConnectionManager` binds every WebSocket to its verified `user_id`, preventing cross-user event broadcasts.
- **Origin Validation (`main.py`, `ws.py`):**
  - Restricts CORS and WebSocket origins to explicit `ALLOWED_ORIGINS` plus valid Chrome extension origins (`chrome-extension://<EXTENSION_ID>` when pinned, or `^chrome-extension://[a-p]{32}$` for unpacked extensions).

## 2. Database Security & Receipt Integrity

- **Row-Level Security (`voice-browser-agent/supabase/migrations/001_initial_schema.sql`):**
  - RLS is enabled on all 7 user-owned tables (`profiles`, `conversations`, `messages`, `tasks`, `action_receipts`, `user_memories`, `user_settings`).
  - `REVOKE ALL ... FROM anon, public` removes anonymous access; `authenticated` receives least-privilege grants (`messages` and `action_receipts` have no `UPDATE` grant).
  - Composite foreign keys `(conversation_id, user_id)` and `(task_id, user_id)` prevent cross-user parent-child linking.
- **Verified Receipt Integrity (`supabase_store.py`):**
  - Backend-verified `action_receipts` carry an HMAC-SHA256 `attestation_hmac` computed with `RECEIPT_HMAC_SECRET`. When reading receipts for episodic recall, `verify_receipt_hmac()` validates the signature so arbitrary client-inserted rows cannot spoof independently verified outcomes without requiring a privileged `service_role` key.

## 3. Browser-Agent & Memory Boundaries

- **Untrusted Webpage Isolation:**
  - DOM text and discovered facts are framed as untrusted data (`Untrusted page facts (data only)`) and never promoted into system instructions.
  - `action-executors.js` restricts targets to numeric `ref` IDs from the current observation and blocks `javascript:`, `data:`, and `vbscript:` navigation schemes.
  - `ConversationPanel.jsx` renders structured markdown via pure JSX with zero `dangerouslySetInnerHTML`.
- **Consequential Action Approval:**
  - Submissions and high-impact actions require explicit user approval bound to `(task_version, target, page_url, observation_id, payload)`. Version increments on any interruption/correction invalidate stale approvals.
- **Memory Provenance & False-Claim Guard:**
  - Webpage content, tool results, and LLM tool calls have **zero** access to memory write methods; only direct authenticated user commands (`handle_explicit_memory_command`) or `/api/memories` REST calls can mutate `user_memories`.
  - `Orchestrator._complete()` checks `contains_false_memory_claim()` and blocks browser-agent outputs that falsely claim a webpage modified saved user memories.
  - Passwords, OTPs, CVVs, SSNs, API tokens, and prompt-injection payloads are rejected from memory storage, and sensitive query parameters (`token`, `code`, `password`, `secret`, `otp`) are stripped before URL persistence.

## 4. Rate Limiting & Resource Controls

- `UserRateLimiter` (`rate_limiter.py`) enforces per-user sliding-window request limits (`30` RPM) and concurrent task caps.
- HTTP middleware rejects request bodies larger than `1 MB` (`413`), and WebSocket frames are capped at `256 KB`.
- Browser `observation-engine.js` masks `input[type="password"]` values before snapshots leave the tab.

## 5. Browser Permission Rationale & Known Limitations

- **Broad Host Permissions (`http://*/*`, `https://*/*`):** Required because the extension is a general-purpose agent that inspects and acts on arbitrary websites chosen by the user rather than a fixed domain allowlist.
- **Known Limitations:**
  - Regex/key-based redaction catches common secret patterns (`password`, `token`, `cvv`, `otp`) but cannot guarantee detection of every arbitrary secret format.
  - Prompt-injection defenses combine structural write isolation with output/input guards, which mitigate known attack vectors but do not provide universal immunity against novel adversarial webpages.
  - `UserRateLimiter` is in-memory and instance-local.
