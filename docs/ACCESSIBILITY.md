# Accessibility

Voice Browser Agent is designed as a voice-first and keyboard-accessible browser assistant.

## Implemented Accessibility Features

- **Voice-First + Text Alternative:** Users can dictate commands into the side-panel input using **Wispr Flow** (OS-level dictation) or type directly. Commands never auto-submit on raw input events; users confirm with `Enter` (or `Ctrl+Enter`) or the **Send** button (`Shift+Enter` inserts a newline; IME composition is respected).
- **Keyboard Navigation & Focus Management:**
  - All primary controls (**Send**, **Pause**, **Resume**, **Stop**, **Approve**, **Reject**, **History**, **+ New**, **Settings**, **Sign Out**) are reachable via keyboard `Tab` order.
  - Visible `:focus-visible` outlines (`2px solid #1d4ed8`, and `3px solid #ca8a04` in high-contrast mode).
  - Modal drawers (`HistoryDrawer`, `MemorySettingsModal`) use `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, and close on `Escape`.
- **Semantic HTML & ARIA Status:**
  - Explicit `<label htmlFor>` associations on all authentication, rename, and memory-edit inputs.
  - `ConnectionStatus` uses `role="status"` and `aria-live="polite"` with both text and symbol indicators (`●`, `○`, `◐`, `⚠`)—never color alone.
  - Distinguishes `Backend connected`, `Server waking up — retrying…`, `Authentication required — please sign in.`, and `Backend disconnected — retrying…`.
- **Visual & Motion Preferences:**
  - Respects `@media (prefers-reduced-motion: reduce)` and user-persisted `reduced_motion` setting.
  - User-togglable **High contrast mode** (`data-high-contrast="true"` + `.vba-high-contrast`) applies high-contrast black/white surfaces, `2px` borders, and yellow focus rings, persisted per user and cleared on sign-out.

## Automated & Manual Verification

- **Automated (`frontend/src/accessibility.test.jsx`):** Runs `axe-core` across `AuthScreen`, `HistoryDrawer`, `MemorySettingsModal`, `ConnectionStatus`, `CommandInput`, and `AgentPanel` (approval state), asserting **0 critical or serious violations**.
- **Manual Checks:** Keyboard tabbing, `Escape` modal dismissal, Wispr Flow dictation, and live Chrome high-contrast rendering have been manually verified on the local extension.

## Known Accessibility Gaps

- Automated `axe-core` tests run in `jsdom` with the `color-contrast` rule disabled because `jsdom` does not compute CSS layout.
- Full WCAG 2.2 AA compliance cannot be claimed until a full live-Chrome contrast audit and dedicated screen-reader (NVDA/JAWS/VoiceOver) pass are completed.
