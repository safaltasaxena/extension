
# Development Guidelines, Open-Source Reuse and Antigravity Rules

Version: 3.1

## 1. Purpose of This Document

This document defines permanent engineering guidelines,
open-source reuse requirements, development constraints,
and working rules for Antigravity.

It is NOT an implementation prompt.

Individual implementation phases will be assigned
separately by the developer.

Do not independently start implementation or advance
to another phase based on this document.

The developer will provide:
- Current phase instructions.
- Implementation objectives.
- Approved technical decisions.
- Feedback from manual testing.
- Explicit permission to proceed.

Follow the current assigned phase only.

---

## 2. Mandatory Project Understanding

Read and understand the following specifications:

1. 01_PRODUCT_AND_REQUIREMENTS.md
2. 02_SYSTEM_ARCHITECTURE_AND_STACK.md
3. 03_AGENT_BEHAVIOUR_AND_FEATURES.md
4. 04_SECURITY_EVALUATION_AND_TESTING.md
5. 05_BUILD_PLAN_REUSE_AND_ANTIGRAVITY.md

These documents collectively define the project.

Read them during initial onboarding and revisit relevant
sections when necessary.

Do not repeatedly read all five documents for every
minor implementation task.

If a subsequent developer instruction changes a
requirement, identify the affected specification and
record the approved change.

Do not silently resolve conflicting requirements.

---

## 3. Non-Negotiable Product Direction

The product is a general-purpose, voice-controlled
browser agent.

It is NOT:
- A CRM automation tool.
- A collection of predefined website workflows.
- A website-specific form filler.
- A speech-to-text wrapper.
- A chatbot that only provides instructions.

The architecture must support unfamiliar websites
through dynamic observation, reasoning and interaction.

CRM deal creation is only one validation scenario.

Never introduce website-specific core logic merely
to make a demonstration succeed.

The same generic architecture must support different
websites, page layouts and task categories.

Do not promise universal compatibility where technical
limitations prevent reliable interaction.

---

## 4. Development Priorities

Prioritize:

1. Reusing existing working implementations.
2. General-purpose browser interaction.
3. Accurate webpage understanding.
4. Reliable task execution.
5. Transparent action reporting.
6. Actual outcome verification.
7. User interruption and correction.
8. Security and user approval.
9. Conversational and persistent memory.
10. Low latency and reasonable model costs.
11. Maintainable architecture.
12. Meaningful evaluation.

Do not prioritize cosmetic improvements or unnecessary
infrastructure over core functionality.

The developer has limited coding-agent credits and
a short submission timeline.

Every significant implementation decision must consider
development time, reliability and cost.

---

## 5. Candidate Open-Source Repositories

The following repositories are candidates for investigation.

Their current availability, licensing, implementation
quality and compatibility have not yet been verified.

| Repository | Potential Investigation Area |
|---|---|
| kiki-group/kiki-oss | Browser-agent implementation |
| youneslaaroussi/Phantom | Browser-agent architecture |
| imshaikot/browsentic | Browser interaction and extension |
| browser-use/browser-use | Browser observation and agent patterns |
| browserbase/stagehand | Semantic browser interaction |
| microsoft/playwright | Browser interaction and testing |

### Repository URLs

- https://github.com/kiki-group/kiki-oss
- https://github.com/youneslaaroussi/Phantom
- https://github.com/imshaikot/browsentic
- https://github.com/browser-use/browser-use
- https://github.com/browserbase/stagehand
- https://github.com/microsoft/playwright

These repositories are starting points, not mandatory
dependencies.

Additional repositories may be investigated if the
listed candidates do not satisfy a specific requirement.

Do not expand the investigation unnecessarily.

Do not assume a repository supports a feature merely
because its README mentions that feature.

Inspect the actual implementation.

---

## 6. Mandatory Open-Source Reuse Strategy

The objective is to reuse reliable existing code wherever
technically appropriate and legally permitted.

Do not rebuild commodity browser functionality when
a suitable tested implementation already exists.

Antigravity is responsible for conducting the technical
repository investigation.

The developer should not need to manually investigate
every candidate repository.

### 6.1 Lightweight Screening

Initially inspect each candidate's:

- README.
- Repository structure.
- License.
- Technology stack.
- Maintenance status.
- Relevant implementation areas.
- Installation requirements.
- Dependency overhead.
- Browser control mechanism.
- Manifest V3 compatibility.
- Active browser tab compatibility.

Eliminate unsuitable candidates early.

Do not clone every repository or read every source file.

### 6.2 Select Promising Candidates

Shortlist only the most technically suitable repositories.

Prefer one primary foundation with selectively reused
supporting components.

Avoid combining multiple complete browser-agent
frameworks unless there is a clear technical reason.

Distinguish between:

- Chrome extensions operating inside existing tabs.
- Playwright-controlled browser instances.
- Chrome DevTools Protocol connections.
- Remote browser automation services.
- Independently launched browser sessions.

A repository that automates a separate browser instance
does not automatically support our Chrome extension
execution model.

### 6.3 Identify Exact Reusable Source Code

Locate actual source files, functions and classes for:

#### Extension Infrastructure

- Manifest V3 configuration.
- Background service workers.
- Side-panel initialization.
- Content-script injection.
- Active-tab discovery.
- Tab and frame management.
- Browser message passing.
- Permission management.
- Navigation event handling.
- Service-worker lifecycle management.

#### Page Understanding

- DOM extraction.
- Semantic element identification.
- Accessibility-oriented observations.
- Interactive element discovery.
- Visible text extraction.
- Element reference generation.
- Form label association.
- Visibility and enabled-state detection.
- Dynamic DOM change detection.
- Supported iframe handling.
- Supported shadow DOM handling.
- Screenshot capture.

#### Browser Interaction

- Clicking buttons and links.
- Filling input fields.
- Selecting dropdown options.
- Checkbox and radio interaction.
- Keyboard interaction.
- Scrolling.
- Navigation.
- Opening menus.
- Handling dialogs.
- Waiting for page changes.
- Element reference validation.
- Coordinate-based interaction where supported.

#### Agent Infrastructure

- Structured browser action schemas.
- Observation-action loops.
- Generic planning mechanisms.
- Action validation.
- Action verification.
- Error recovery.
- Retry handling.
- Task-state management.
- Cancellation mechanisms.

#### Testing Infrastructure

- Browser fixtures.
- Extension testing.
- Browser action tests.
- Integration tests.
- Existing regression tests.

Identify reusable implementations, not merely
repository names.

### 6.4 Verify Compatibility

For every proposed reusable component, determine:

- What the component actually does.
- How it works.
- What dependencies it requires.
- Whether it supports the intended browser model.
- Whether it can be reused independently.
- Whether adaptation is necessary.
- Whether its license permits the intended reuse.
- Whether existing tests are available.

Distinguish source inspection from runtime verification.

Do not describe inspected code as successfully tested.

### 6.5 Verify Existing Functionality

Before modifying or integrating approved upstream code:

1. Record the source revision or commit.
2. Identify existing tests or demonstrations.
3. Run the smallest relevant baseline test.
4. Record the actual result.
5. Identify any environment or compatibility issues.
6. Preserve the baseline behaviour during integration.

If execution is not possible, mark the component
as unverified and explain why.

Do not fabricate successful test results.

Repository cloning, dependency installation and source
integration must occur only within an approved phase.

### 6.6 Prepare the Reuse Matrix

Maintain a concise reuse matrix containing:

| Field | Required Information |
|---|---|
| Repository | Upstream repository |
| Revision | Commit SHA or version |
| Source path | Exact source file |
| Symbol | Relevant function or class |
| Capability | Functionality being reused |
| Evidence | Source inspection or test evidence |
| Verification | Inspected, tested, failed or unverified |
| License | Applicable license |
| Dependencies | Required dependencies |
| Destination | Intended project path |
| Adaptation | Required modifications |
| Attribution | Required notices |

The matrix must contain real findings.

Never invent file paths, function names, licenses,
repository capabilities or test outcomes.

### 6.7 Obtain Approval

Before integrating selected code, present:

- Recommended primary foundation.
- Exact modules proposed for reuse.
- Reasons for selecting those modules.
- Compatibility limitations.
- Licensing implications.
- Required dependencies.
- Planned adaptations.
- Components requiring original implementation.

Wait for developer approval when required by the
current phase instructions.

### 6.8 Selective Integration

After approval:

- Obtain source code at a recorded revision.
- Use a temporary third-party audit workspace.
- Copy, import or adapt only necessary components.
- Preserve applicable license and attribution notices.
- Preserve relevant dependency license requirements.
- Prefer thin adapters over unnecessary rewrites.
- Keep upstream code distinguishable where practical.
- Run relevant regression tests.

Do not copy an entire repository without a justified
technical reason and explicit approval.

Do not copy code with unclear licensing.

Do not integrate potentially reciprocal licenses,
including AGPL, without explicit license review.

### 6.9 Regression Testing

After integrating or modifying reused components:

- Run relevant baseline tests.
- Run project integration tests.
- Verify browser permissions.
- Verify compatibility with project contracts.
- Record failures and modifications.

If a previously working component breaks, investigate
the smallest relevant change before rewriting it.

---

## 7. Reuse Versus Original Implementation

The following table defines preferred approaches.

It is not a mandatory implementation boundary.

| Component | Preferred Approach |
|---|---|
| Manifest V3 configuration | Reuse |
| Extension side-panel infrastructure | Reuse or adapt |
| Background service worker | Reuse or adapt |
| Content-script communication | Reuse |
| DOM extraction | Reuse |
| Semantic element identification | Reuse |
| Browser action primitives | Reuse |
| Dynamic page observation | Reuse or adapt |
| Browser lifecycle management | Reuse |
| Screenshot capture | Reuse |
| Visual interaction primitives | Reuse or adapt |
| Generic agent components | Reuse or adapt |
| React product interface | Build or adapt |
| Wispr Flow integration | Integrate |
| FastAPI communication contracts | Build or adapt |
| Task-state management | Reuse or build |
| Persistent conversation storage | Build using established libraries |
| Interruption and cancellation | Reuse or build |
| Context-preserving corrections | Build or adapt |
| Approval enforcement | Build or adapt |
| Verification policy | Build around reusable primitives |
| Evaluation framework | Build using established tools |

If an existing implementation satisfies our requirements,
reuse it rather than rebuilding it for originality.

The project's contribution is the integrated experience,
reliable execution, conversational control, verification,
security and evaluation.

---

## 8. General-Purpose Browser Interaction Rules

The agent must discover websites dynamically.

Do not hardcode:
- Website-specific selectors.
- Website-specific field mappings.
- Fixed navigation sequences.
- Known CRM routes.
- Predefined website workflows.
- Assumed destination URLs.

Generic browser action primitives are allowed.

For example:
- CLICK
- FILL
- SELECT
- SCROLL
- NAVIGATE
- OBSERVE
- EXTRACT
- PRESS_KEY

The model decides which action to perform, which
element to target and what values to use.

The execution layer performs validated actions using
tested browser interaction functions.

Do not execute unrestricted model-generated JavaScript.

---

## 9. Dynamic Website Exploration

The agent must not assume that every destination URL
is directly available in the current page's HTML.

Support discovery through:

- Visible links.
- Navigation menus.
- Buttons.
- Dropdown menus.
- Profile menus.
- Footer links.
- Website search.
- Multi-step navigation.
- JavaScript-based navigation.
- Dynamically rendered page elements.

After relevant interactions, observe the updated
page state before deciding the next action.

Do not require a complete website map before execution.

If ordinary navigation cannot locate a public page,
consider:

- Public website search.
- Publicly available sitemap information.
- External search for the website's public pages,
  if a suitable search integration is available.

Validate the destination and respect permissions.

Do not guess private endpoints or probe restricted routes.

Use bounded exploration to prevent unnecessary actions,
infinite loops and excessive model consumption.

If a destination cannot be discovered reliably,
ask the user or report the limitation.

---

## 10. DOM-First and Visual Fallback Strategy

Prefer structured DOM-based observations because they
usually provide efficient and precise access to:

- Element roles.
- Labels.
- Text.
- Links.
- Input values.
- Interactive controls.
- Visibility.
- Page relationships.

However, DOM extraction alone may be insufficient for:

- Canvas-based interfaces.
- Unusual custom controls.
- Visually rendered elements.
- Inaccessible page structures.

When necessary, use a screenshot-based understanding
fallback if the relevant capability is available.

A visual fallback may include:

1. Capturing the authorized browser tab.
2. Identifying relevant visual elements.
3. Mapping visual coordinates to the current viewport.
4. Performing validated coordinate-based interaction.
5. Observing the resulting page state.
6. Verifying the action outcome.

Coordinate interaction must account for viewport changes,
scroll position, zoom and device pixel ratio.

Do not claim that visual clicking works until the
execution mechanism has been implemented and tested.

Avoid unnecessary screenshots to reduce cost and
protect user privacy.

Do not bypass browser or website security restrictions.

---

## 11. Wispr Flow Integration Rules

Wispr Flow is the speech-to-text input layer.

It is not responsible for:
- Website understanding.
- Agent reasoning.
- Browser navigation.
- Form filling.
- Task orchestration.
- Verification.

Investigate officially supported integration methods.

Do not assume the existence of:
- Public streaming APIs.
- Public speech recognition SDKs.
- Real-time transcript webhooks.
- Programmatic microphone control.

If supported desktop dictation is the available
integration method, use a dedicated command input
inside the extension side panel.

Verify that dictated text reaches the command input
rather than an unintended website field.

Maintain typed input as a fallback.

Keep the transcript adapter independent of the agent.

Do not reverse-engineer private Wispr endpoints.

Do not advertise continuous live transcription or
hands-free interruption unless actually implemented
and verified.

---

## 12. Conversational and Persistent Memory

Browser history and application memory are separate.

The agent must maintain its own conversation and
task history.

### Short-Term Memory

Maintain:
- Current user goal.
- Conversation context.
- Collected values.
- Missing information.
- User corrections.
- Current browser state.
- Completed actions.
- Pending actions.
- Verification evidence.
- Task version and cancellation state.

### Persistent Memory

Support:
- Previous conversations.
- Previous agent tasks.
- Relevant user-provided information.
- Explicitly saved preferences.
- Task outcomes.
- Conversation restoration after restarting.
- Relevant cross-conversation context retrieval.

PostgreSQL is the proposed persistent storage layer.

Supabase PostgreSQL is the preferred initial provider,
subject to approved implementation decisions.

Use established database libraries and migrations.

Do not introduce a vector database, embeddings or RAG
unless a demonstrated retrieval requirement exists.

Use conversation IDs, user IDs, task IDs and structured
metadata for initial memory retrieval.

### Memory Security

Do not collect or persist:
- Browser-wide browsing history.
- Cookies.
- Passwords.
- Authentication tokens.
- API keys.
- Unrelated tab contents.
- Unnecessary sensitive personal information.

The browser handles existing website authentication.

The agent does not need to extract authentication
credentials to interact with an authorized session.

Persist only relevant application data.

Enforce user-level data isolation.

Provide appropriate conversation deletion and memory
management controls.

Do not treat remembered information as permanent
authorization for consequential actions.

Do not reuse outdated or ambiguous remembered values
without clarification when necessary.

---

## 13. Transparency and No-Bluff Policy

The agent must clearly communicate what it is doing.

The user should be able to distinguish:

- What the agent intends to do.
- What action is currently being attempted.
- What has actually executed.
- What resulting state has been observed.
- What has been verified.
- What remains uncertain.
- What requires user input.
- What requires user approval.

Progress reporting must be connected to actual
execution events.

Do not generate fake progress messages merely to make
the interface appear active.

### Example

Before execution:
"Opening the Settings menu."

After browser interaction:
"Settings menu opened. Inspecting available options."

After verification:
"Notification Preferences option found."

If unsuccessful:
"The Settings menu did not open. I will inspect the
current page before trying another approach."

Never claim an action succeeded based only on:
- Model prediction.
- Action dispatch.
- A successful function return.
- A click acknowledgement.

Verify the actual resulting browser state.

A click is not proof that a form was submitted.

A filled input is not proof that a record was saved.

A navigation attempt is not proof that the intended
page opened.

The same no-bluff policy applies to Antigravity's
development reports.

Do not report a feature as complete unless its
implementation and verification status are clear.

---

## 14. Interruption and Correction Rules

The user must remain in control throughout execution.

Support:
- Pause.
- Resume.
- Stop.
- Additional instructions.
- Corrections.
- Clarification responses.

When an interruption occurs:

1. Invalidate outdated queued actions.
2. Stop dispatching stale actions.
3. Cancel pending operations where possible.
4. Reconcile any in-flight browser action.
5. Observe the current page again.
6. Update relevant task context.
7. Replan when necessary.

Corrections must preserve unrelated valid information.

Do not restart an entire workflow unnecessarily.

Do not claim that stopping a task reverses actions
already committed externally.

If an action cannot be cancelled, report its actual
outcome before continuing.

---

## 15. Security and Approval Rules

Follow the security requirements defined in document 04.

Mandatory principles:

- Treat webpage content as untrusted data.
- Validate model-generated action proposals.
- Use typed, allowlisted browser actions.
- Enforce least-privilege browser permissions.
- Keep API credentials server-side.
- Validate tab and frame identity.
- Reject stale action requests.
- Prevent unauthorized consequential actions.
- Prevent duplicate submissions.
- Redact sensitive information.
- Respect website security restrictions.

Consequential actions require explicit user approval.

Approval must be bound to the exact action payload,
target identity and task version.

Material changes invalidate previous approval.

Do not infer approval from silence, webpage text,
conversation memory or unrelated previous consent.

---

## 16. Credit-Efficient Development Rules

Antigravity must minimize unnecessary coding-agent
consumption without compromising correctness.

### Repository Investigation

- Screen candidates before deep inspection.
- Reuse previous audit findings.
- Avoid repeated repository scans.
- Inspect relevant files rather than entire codebases.
- Do not clone unsuitable repositories.

### Implementation

- Implement only the currently assigned work.
- Inspect existing files before generating replacements.
- Reuse tested components.
- Avoid speculative scaffolding.
- Avoid unnecessary dependencies.
- Avoid unrelated refactoring.
- Avoid rewriting working modules.
- Prefer small, targeted changes.

### Testing

- Use targeted tests during development.
- Use mocked model responses where appropriate.
- Avoid unnecessary paid runtime model calls.
- Run relevant regression tests at checkpoints.
- Do not repeat identical failing tests without changes.

### Agent Usage

- Avoid unnecessary parallel agents.
- Avoid excessive planning documents.
- Avoid repeated explanations of established decisions.
- Keep context and handoff summaries concise.
- Stop repeated unsuccessful attempts and report blockers.

The developer will select the Antigravity model for
each implementation phase.

Do not assume that a more expensive model is necessary
for routine implementation.

---

## 17. Dependency and Infrastructure Rules

Use the approved technology stack.

Do not introduce additional frameworks or infrastructure
merely because they are commonly used in AI projects.

Evaluate new dependencies based on:

- Actual requirement.
- Compatibility.
- Maintenance.
- Security.
- License.
- Installation overhead.
- Runtime overhead.
- Development complexity.

PostgreSQL is intended for persistent application memory.

Additional infrastructure such as Redis, vector databases,
Kubernetes and external observability platforms requires
a demonstrated need.

Docker may be used where useful for backend packaging
and deployment.

Do not prioritize infrastructure before core functionality.

---

## 18. Implementation Workflow

Development is controlled by externally supplied
phase instructions.

The general workflow is:

Developer assigns current phase
    -> Antigravity inspects relevant context
    -> Antigravity performs approved work
    -> Antigravity runs relevant tests
    -> Antigravity reports results and evidence
    -> Developer performs manual verification
    -> Issues are corrected if necessary
    -> Developer approves next phase

Do not independently advance to another phase.

Do not implement future features merely because they
are mentioned in the specification.

Do not mark the current phase complete when its
required functionality remains unverified.

If a technical blocker prevents completion, stop and
report the blocker.

---

## 19. Mandatory Evidence-Based Reporting

Every implementation handoff must distinguish:

| Status | Meaning |
|---|---|
| Planned | Not implemented |
| Implemented | Code exists |
| Inspected | Code has been reviewed |
| Tested | A relevant test was executed |
| Passed | The executed test passed |
| Failed | The executed test failed |
| Partially working | Some expected behaviour works |
| Unverified | Reliable verification is unavailable |
| Blocked | A known issue prevents progress |

Do not use these statuses interchangeably.

Do not claim:
- A repository was inspected if it was not.
- Code was reused if it was rewritten independently.
- A test passed if it was not executed.
- A feature works merely because code exists.
- A browser task succeeded without evidence.
- A performance target was achieved without measurement.

Where practical, provide:
- Exact source paths.
- Relevant function names.
- Test commands.
- Actual test output.
- Error messages.
- Observed browser behaviour.
- Reproduction steps.

The developer may request specific evidence before
approving further implementation.

---

## 20. Mandatory Phase Handoff Format

At the end of each assigned phase, provide a concise
report using the following structure.

### A. Objective

State what the current phase was intended to achieve.

### B. Completed Work

Describe what was actually implemented.

### C. Files Changed

| File | Change | Purpose |
|---|---|---|

List actual modified or created files.

### D. Open-Source Reuse

| Repository | Source File | Destination | Adaptation |
|---|---|---|---|

Include source revision, licensing and verification
details where relevant.

If no upstream code was reused, explain why.

### E. Tests Executed

| Test or Command | Actual Result | Status |
|---|---|---|

Report actual results, not expected results.

### F. Manual Verification

Explain:

- What the developer should open or run.
- Exact commands required.
- What behaviour should be visible.
- What successful behaviour looks like.
- What failure looks like.

Do not require the developer to understand every
implementation detail to perform the test.

### G. Technical Decisions

List significant decisions and their justification.

Identify decisions made without explicit developer
guidance.

### H. Blockers and Limitations

Report:
- Unresolved issues.
- Failed tests.
- Missing capabilities.
- Compatibility limitations.
- Unverified assumptions.

### I. Current State

Clearly state whether the assigned phase is:

- Ready for manual verification.
- Partially complete.
- Blocked.
- Verified against its current requirements.

Stop after the handoff.

Wait for the developer's next instruction.

---

## 21. Documentation and Context Management

Keep the five main specification documents as the
primary project reference.

Do not generate unnecessary additional Markdown files.

Maintain concise records of:

- Approved technical decisions.
- Repository audit findings.
- Reused source code.
- Important implementation changes.
- Known limitations.
- Test results.
- Current project state.

Use an existing approved handoff location or README
section where practical.

Do not duplicate the entire project specification
inside every implementation report.

Update relevant documentation when an approved
implementation decision changes the architecture.

Never silently change the product's requirements.

---

## 22. Final Definition of Done

The final project should demonstrate one general-purpose
browser-agent architecture capable of operating across
different websites and task categories.

Required capabilities:

- Natural-language voice input.
- Typed input fallback.
- Dynamic webpage understanding.
- Dynamic website exploration.
- Browser navigation.
- Generic browser interaction.
- Form filling.
- Information extraction.
- Conversational clarification.
- Stateful multi-step execution.
- Persistent conversation history.
- Relevant cross-conversation memory.
- User interruption.
- Context-preserving corrections.
- Transparent live action reporting.
- Consequential-action approval.
- Verified outcomes.
- Honest failure reporting.
- Generalization across unfamiliar layouts.

Evaluate the same implementation across multiple
task categories.

Do not hardcode separate workflows to make individual
demonstrations appear successful.

Record actual evaluation results and limitations.

Do not fabricate performance metrics.

Do not claim production readiness without sufficient
testing evidence.

---

## 23. Final Instruction to Antigravity

This document defines permanent development rules.

It does not authorize implementation.

Wait for the developer's current phase prompt.

Reuse what already works.
Build only what is necessary.
Verify what is implemented.
Report what actually happened.
Disclose uncertainty and limitations.
Protect user control.
Conserve development credits.

Never bluff.
Never silently advance to another phase.

---

## 24. Coding and Documentation Standards

These standards apply permanently to all implementation phases.

The developer must be able to read, understand, debug and maintain the entire codebase.

### File-Level Documentation

At the top of every source file, include a short explanation of:

- What the file does.
- Its primary responsibility.

Keep this explanation to approximately 1–3 lines.

Use Python module docstrings, JavaScript block comments or the
appropriate language convention.

Do not add comments to strict JSON files where comments are invalid.

### Function and Class Documentation

Every authored function, method and class must have a concise
docstring, JSDoc or equivalent explanation.

Explain:

- What it does.
- Important inputs or outputs when not obvious.
- Important side effects when applicable.

Add short comments before meaningful logical blocks when their
purpose is not immediately clear.

Do not comment every obvious line.

Avoid lengthy or repetitive documentation.

Preserve upstream license notices and attribution when reusing code.

Do not rewrite verified upstream internals merely to change their
documentation style. Document reused modules through concise adapter
comments where appropriate.

### Code Simplicity

- Use straightforward, readable implementations.
- Prefer small functions with clear responsibilities.
- Use descriptive variable and function names.
- Avoid unnecessarily nested logic.
- Avoid clever one-liners that reduce readability.
- Avoid unnecessary classes, inheritance and design patterns.
- Avoid excessive abstraction layers.
- Avoid god classes and oversized files.
- Avoid premature optimization.
- Avoid unnecessary frameworks and dependencies.
- Use consistent error handling.
- Provide meaningful debugging logs.
- Keep components independently testable.

Do not sacrifice security, correctness or reliability for shorter code.

If complexity is genuinely necessary, explain why and isolate it
within a clearly defined module.

The goal is production-quality behaviour with understandable code,
not unnecessarily sophisticated engineering.
