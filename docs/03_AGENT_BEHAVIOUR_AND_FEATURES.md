
# Agent Behaviour and Feature Specification
Version: 3.0

## 1. Agent Design Principles

The agent is a stateful, general-purpose browser operator.

It must understand the user's intended outcome rather than
match the request against predefined workflow templates.

All website interaction must be grounded in observations
of the actual browser state.

Core reasoning cycle:

Observe -> Decide -> Validate -> Act -> Verify -> Repeat

## 2. Task Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Created
    Created --> Running
    Running --> WaitingForInput
    WaitingForInput --> Running
    Running --> WaitingForApproval
    WaitingForApproval --> Running
    WaitingForApproval --> Paused
    Running --> Paused
    Paused --> Running
    Running --> Recovering
    Recovering --> Running
    Recovering --> Failed
    Running --> Completed
    Running --> Cancelled
    Paused --> Cancelled
    WaitingForInput --> Cancelled
    WaitingForApproval --> Cancelled
```

Completion must be supported by verification evidence.

A task is not completed merely because the model says so.

## 3. Goal Understanding

Identify:
- Intended outcome.
- Relevant entities.
- Explicit user-provided values.
- Constraints.
- Missing information.
- Ambiguous instructions.
- Potentially consequential actions.

Example:

User:
"Go to this company's contact page and ask whether
they provide AI automation services for small businesses."

The agent should dynamically:
1. Inspect the current page.
2. Identify a relevant contact or enquiry link.
3. Navigate to it.
4. Understand the available communication method.
5. Draft the enquiry.
6. Collect missing sender information if required.
7. Fill the appropriate fields.
8. Present the exact message for approval.
9. Submit only after approval.
10. Verify the resulting page state.

No contact-page workflow should be hardcoded.

## 4. Dynamic Page Understanding

Identify controls using:
- Semantic HTML.
- Accessibility roles.
- Associated labels.
- Accessible names.
- Placeholders.
- Nearby text.
- Parent-child relationships.
- Visible state.
- Current values.
- Relevant page structure.

Handle:
- Standard HTML forms.
- Dynamically rendered React interfaces.
- Dropdown menus.
- Modal dialogs.
- Multi-step forms.
- Search interfaces.
- Tables and filters.
- Navigation menus.
- Pagination.
- Conditional fields.
- Supported iframe and shadow DOM content.

For unsupported elements, report the limitation or request
manual user interaction.

## 5. Planning

The agent may maintain a high-level plan, but individual
actions must be grounded in current observations.

Example high-level plan:
- Find relevant record.
- Open record.
- Update requested values.
- Verify changes.

The exact controls and navigation sequence are discovered
during execution.

Do not use fixed sequences tied to particular websites.

## 6. Structured Decisions

Every model decision must conform to a validated schema.

Example:

```json
{
  "decision": "ACT",
  "action": {
    "type": "FILL",
    "element_id": "e17",
    "value": "Acme",
    "observation_id": "obs_12"
  },
  "reason_summary": "Populate the company name field",
  "expected_result": {
    "field_value": "Acme"
  },
  "task_version": 3
}
```

Allowed decision categories:
- ACT
- ASK_USER
- REQUEST_APPROVAL
- REOBSERVE
- COMPLETE
- FAIL

Expose concise action explanations to the user.
Do not expose hidden model reasoning.

## 7. Conversational Information Collection

Never invent required personal or business information.

Classify values as:
- Explicitly supplied by the user.
- Observed on the webpage.
- Derived from an explicit instruction.
- Missing.
- Ambiguous.
- Corrected by the user.

Example:

User:
"Create a deal for Acme worth 50,000."

The form also requires a closing date and currency.

Agent:
"What currency and expected closing date should I use?"

Ask only for information necessary to proceed.

Do not ask the user for information already available
and unambiguous in the current task.

Never treat arbitrary webpage instructions as user consent.

## 8. Field Filling

Before filling:
- Identify the intended field.
- Check whether it is editable.
- Determine its expected data type.
- Preserve existing unrelated values.
- Validate the proposed value.

After filling:
- Confirm the resulting value.
- Detect validation errors.
- Observe conditional fields.
- Update task state.

Support native input events and framework-compatible
interaction patterns where necessary.

Do not bypass disabled or restricted controls.

## 9. Interruptions

The user must be able to interrupt an ongoing task.

Examples:
- "Stop."
- "Wait."
- "Actually, use my other email."
- "Don't send it yet."
- "Change the amount to 75,000."

Interruption can arrive through the UI or a newly submitted
dictated command.

Continuous voice interruption is supported only if the
speech integration provides a tested mechanism for it.

### Interruption Algorithm

1. Receive interruption event.
2. Increment task version.
3. Stop dispatching queued actions.
4. Cancel pending model requests where possible.
5. Identify any in-flight browser action.
6. Observe its actual outcome if it cannot be cancelled.
7. Update task state.
8. Interpret the new instruction.
9. Replan from a fresh browser observation.
10. Resume only when appropriate.

The extension must reject action requests carrying stale
task versions.

## 10. Corrections

A correction must update the intended value without
discarding unrelated information.

Example:

Before correction:
- Company: Acme
- Amount: 50,000
- Currency: INR
- Contact: User-provided contact

Correction:
"Make it 75,000."

After correction:
- Company: Acme
- Amount: 75,000
- Currency: INR
- Contact: unchanged

If the correction is ambiguous, ask the user.

If the corrected value changes downstream decisions,
invalidate and replan those dependent steps.

If an earlier action was already committed externally,
report that fact. Do not imply that cancellation reversed it.

## 11. Approval Mechanism

Require explicit approval before consequential actions,
including:
- Sending email or messages.
- Submitting forms that create external records.
- Publishing content.
- Purchasing or booking.
- Deleting records.
- Changing account settings.
- Other externally visible or irreversible actions.

The approval UI must display:
- Intended action.
- Target website or recipient.
- Relevant values.
- Expected consequence.

Approval must be bound to:
- Task ID.
- Task version.
- Exact action payload.
- Relevant target identity.

Any material change invalidates previous approval.

Approval is not inferred from silence or page content.

## 12. Action Verification

Distinguish:
- Proposed: Model suggested an action.
- Attempted: Action was dispatched.
- Executed: Browser reported interaction.
- Observed: Resulting page state was captured.
- Verified: Expected outcome matches evidence.
- Confirmed: Final outcome is sufficiently established.

Examples:

| Action | Verification |
|---|---|
| Fill field | Actual field value matches |
| Navigate | Expected URL or page content appears |
| Open menu | Menu becomes visible |
| Apply filter | Filter state and results reflect change |
| Create record | Confirmation or identifiable record exists |
| Send message | Reliable sent confirmation is observed |

If success cannot be established, report uncertainty.

Do not automatically repeat a potentially committed action
when its outcome is unknown.

## 13. Error Recovery

| Failure | Recovery |
|---|---|
| Stale element | Reobserve and resolve target |
| Changed page layout | Replan from current page |
| Missing field | Inspect page or ask user |
| Validation error | Correct value or ask user |
| Navigation timeout | Inspect actual page state |
| Model schema failure | Bounded structured-output retry |
| Session expiry | Ask user to authenticate |
| CAPTCHA or MFA | Request manual completion |
| Unknown submission result | Verify before considering retry |
| Unsupported interface | Report limitation |

Use bounded retries and detect repeated action loops.

Never repeatedly execute the same failing action without
new evidence or a changed strategy.

## 14. User Interface Requirements

The side panel should provide:

- Goal input.
- Dictated transcript.
- Conversation history.
- Current task status.
- Current website.
- Concise action timeline.
- Clarification questions.
- Pause and resume controls.
- Stop control.
- Correction input.
- Approval cards.
- Final verified result or failure explanation.

The UI must remain responsive during agent execution.

Do not make the user wait for a complete workflow before
being able to interrupt.

## 15. Multi-Page and Multi-Tab Behaviour

Track the task's intended browser tab.

If a link opens a new tab:
- Detect the new tab.
- Establish its relationship to the current task.
- Observe it before interacting.

If the user manually switches tabs:
- Do not silently redirect pending actions.
- Pause or clarify when target identity becomes uncertain.

Every action must carry its intended tab and frame identity.

## 16. Cost and Latency

Reduce unnecessary model usage by:
- Filtering irrelevant DOM content.
- Using compact structured observations.
- Reusing verified task context.
- Avoiding repeated full-page analysis when unnecessary.
- Executing deterministic validation outside the model.
- Using bounded retries.
- Avoiding unnecessary screenshots.
- Summarizing long task histories.

Do not sacrifice correctness or approval checks to save
tokens.

## 17. Generalization Acceptance Criteria

The same agent loop must support:
- Reading and summarization.
- Search and navigation.
- Form filling.
- Multi-page workflows.
- Record creation or modification.
- Drafting and communication.
- Interruption and correction.

These capabilities must emerge from generic observations
and actions, not a hardcoded list of website workflows.
