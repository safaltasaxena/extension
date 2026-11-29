
# System Architecture and Technology Stack
Version: 3.0

## 1. Technology Stack

| Layer | Technology |
|---|---|
| User interface | React + Vite + JavaScript |
| Browser integration | Chrome Extension Manifest V3 |
| Voice input | Wispr Flow |
| Backend | Python 3.11+ and FastAPI |
| Agent reasoning | Gemini behind a provider adapter |
| Data validation | Pydantic |
| Communication | REST and WebSocket |
| Initial task storage | In-memory repository (Phase 1) |
| Persistent storage (Phase 2+) | PostgreSQL via Supabase |
| Backend testing | Pytest |
| Frontend testing | Vitest |
| Browser testing | Playwright |
| Packaging | Vite build and optional Docker backend |

Model and dependency choices must be validated during
Phase 0 against availability, cost and requirements.

Do not introduce additional frameworks without a
demonstrated technical requirement.

## 2. High-Level Architecture

```mermaid
flowchart TD
    U[User] --> W[Wispr Flow]
    W --> UI[React Extension Side Panel]
    U --> UI
    UI <--> API[FastAPI Backend]
    API --> O[Agent Orchestrator]
    O <--> S[Task State]
    O <--> L[LLM Provider]
    O --> V[Action Validator]
    V <--> E[Extension Action Bridge]
    E <--> B[Active Browser Tab]
    B --> P[Page Observation]
    P --> E
    E --> O
    O --> API
```

## 3. Component Responsibilities

### React Side Panel

Responsible for:
- Command input.
- Dictated transcript display.
- Conversation.
- Task progress.
- Clarification questions.
- Pause, resume and stop.
- User corrections.
- Approval requests.
- Error reporting.

The UI must not contain website-specific workflow logic.

### Chrome Extension

Responsible for:
- Active-tab identification.
- Content-script communication.
- DOM and accessibility-oriented page inspection.
- Interactive element identification.
- Validated browser action execution.
- Navigation and tab lifecycle events.
- Fresh observations after actions.
- Permission enforcement.

### FastAPI Backend

Responsible for:
- Task lifecycle management.
- Conversation context.
- Agent orchestration.
- Model-provider abstraction.
- Structured action generation.
- Missing information detection.
- Interruption and correction.
- Approval validation.
- Verification and recovery.
- Execution logs.

## 4. Voice Integration

Wispr Flow is the speech-to-text layer.

It is not the browser automation engine.

Expected initial integration:

Speech
  -> Wispr Flow transcription
  -> Focused extension command input
  -> User command submission
  -> Backend agent

The initial integration method is Wispr Flow desktop
dictation targeting the focused side-panel command input.
No Wispr API key is required for this approach.

Typed input is maintained as a permanent fallback.

An official Wispr Flow Voice Interface API exists
(platform.wisprflow.ai) with WebSocket and REST endpoints.
This may be integrated as an optional future upgrade behind
the TranscriptAdapter interface, subject to developer
approval and API access approval.

Do not reverse-engineer private Wispr endpoints.

Do not assume a public streaming API works without
verifying access and testing the integration end-to-end.

Implement a TranscriptAdapter interface so the speech
provider can be changed without modifying the agent
architecture.

Do not advertise continuous live transcription unless
that capability is actually implemented and tested.

Wispr Flow targeting the actual Chrome side panel must be
manually verified by the developer after the minimal side
panel is implemented. Mark this as unverified until tested.

## 5. Browser Observation

A page observation should include relevant information:

- Observation ID.
- Tab ID.
- Frame ID where applicable.
- URL and page title.
- Visible headings and text.
- Links.
- Form labels.
- Interactive controls.
- Current field values where safe.
- Element roles and accessible names.
- Visibility and enabled state.
- Validation errors.
- Relevant DOM relationships.

Assign temporary element references for each observation.

Do not send the entire raw HTML to the model by default.

Filter irrelevant content and minimize sensitive data.

## 6. Generic Element Representation

Example conceptual schema:

```json
{
  "element_id": "e17",
  "role": "textbox",
  "label": "Company name",
  "input_type": "text",
  "visible": true,
  "enabled": true,
  "required": true,
  "observation_id": "obs_12"
}
```

Element references must be validated before execution.

If an element becomes stale, request a fresh observation
and resolve the target again.

## 7. Browser Action Contract

Supported action types should include:

- OBSERVE
- CLICK
- FILL
- SELECT
- CHECK
- UNCHECK
- SCROLL
- PRESS_KEY
- NAVIGATE
- SWITCH_TAB
- WAIT_FOR_STATE
- EXTRACT

Agent-level decisions additionally include:

- ASK_USER
- REQUEST_APPROVAL
- COMPLETE
- REPORT_FAILURE

Use typed, allowlisted action schemas.

Do not execute arbitrary model-generated JavaScript.

Navigation URLs, target elements and action arguments
must be validated.

## 8. Agent Execution Loop

```mermaid
flowchart TD
    G[User Goal] --> O[Observe Current Page]
    O --> R[Reason About Goal and State]
    R --> D{Next Decision}
    D -->|Missing information| Q[Ask User]
    Q --> O
    D -->|Consequential action| A[Request Approval]
    A -->|Approved| V[Validate Action]
    A -->|Rejected| P[Pause or Replan]
    P --> O
    D -->|Ordinary action| V
    V --> E[Execute Browser Action]
    E --> C[Observe and Verify]
    C -->|Goal incomplete| R
    C -->|Goal verified| F[Report Completion]
    C -->|Recoverable failure| O
    C -->|Unrecoverable failure| X[Report Limitation]
```

The agent should reason incrementally rather than blindly
execute a long sequence generated before observing the page.

Batch only low-risk actions when their dependencies and
verification conditions are understood.

## 9. Communication

Suggested REST endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /health | Backend health |
| POST | /tasks | Create task |
| GET | /tasks/{id} | Read task state |
| POST | /tasks/{id}/message | User input or correction |
| POST | /tasks/{id}/pause | Pause |
| POST | /tasks/{id}/resume | Resume |
| POST | /tasks/{id}/cancel | Cancel |
| POST | /tasks/{id}/approval | Approve or reject |

WebSocket channel:
- Task events.
- Browser action requests.
- Browser action results.
- Progress updates.
- Clarification requests.
- Approval requests.
- Connection status.

Authenticate sessions and validate message schemas.

Do not assume a Manifest V3 service worker remains alive
indefinitely. Handle reconnection and lifecycle changes.

## 10. Task State

Maintain:
- Task ID.
- User goal.
- Conversation history.
- Current tab and page.
- Collected values.
- Missing or ambiguous values.
- Completed actions.
- Pending action.
- Verification evidence.
- Approval state.
- Task version.
- Cancellation state.
- Error and retry information.

Task version changes must invalidate stale queued actions.

## 11. Model Provider

Use an interface such as:

- generate_decision(context)
- validate_structured_output(response)
- get_usage_metadata()

The agent must not depend directly on one model vendor.

Prefer structured outputs.
Validate every model response before browser execution.

Use smaller page observations and limited context windows
to reduce cost.

Use vision only when DOM-based understanding is insufficient,
and only if screenshot capture and privacy controls exist.

## 12. Repository Structure

```text
voice-browser-agent/
├── README.md
├── .gitignore
├── .env.example
├── docs/
│   ├── 01_PRODUCT_AND_REQUIREMENTS.md
│   ├── 02_SYSTEM_ARCHITECTURE_AND_STACK.md
│   ├── 03_AGENT_BEHAVIOUR_AND_FEATURES.md
│   ├── 04_SECURITY_EVALUATION_AND_TESTING.md
│   └── 05_BUILD_PLAN_REUSE_AND_ANTIGRAVITY.md
├── frontend/
│   ├── package.json
│   ├── vite.config.js
│   └── src/
│       ├── components/
│       ├── features/
│       ├── services/
│       ├── hooks/
│       └── App.jsx
├── extension/
│   ├── manifest.json
│   ├── background/
│   ├── content/
│   ├── sidepanel/
│   └── shared/
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   ├── core/
│   │   ├── agent/
│   │   ├── models/
│   │   ├── providers/
│   │   └── services/
│   └── tests/
├── tests/
│   ├── integration/
│   └── e2e/
└── third_party/
```

This structure is a blueprint, not a requirement to
generate empty files and directories.

Phase 0 may refine it based on verified reusable code.

React must build into the extension side-panel package.
Avoid maintaining two separate user interfaces unnecessarily.

## 13. Deployment

Initial demonstration:
- Locally loaded unpacked Chrome extension.
- Local FastAPI backend.
- Wispr Flow installed on the user's machine.
- Server-side model credentials.

Optional deployment:
- Hosted FastAPI backend using HTTPS and authenticated WSS.
- Docker if required by the deployment environment.

A hosted backend does not remove the need for the user
to install the browser extension.

Do not prioritize deployment infrastructure before the
core browser interaction loop works.
