
# Voice Browser Agent — Product and Requirements
Version: 3.0

## 1. Product Vision

Build a general-purpose voice-controlled browser agent that
understands and operates websites dynamically on behalf of
the user.

The user describes a goal through natural language.
The agent understands the current browser page, determines
the necessary actions, executes them, and verifies outcomes.

The product is NOT:
- A CRM-specific automation tool.
- A collection of hardcoded website workflows.
- A simple speech-to-text wrapper.
- A chatbot that merely explains how to perform tasks.
- A form filler restricted to predefined fields.

General-purpose website interaction is a foundational
architectural requirement from day one.

## 2. Core User Experience

1. User opens any supported website.
2. User opens the Chrome extension side panel.
3. User dictates a goal using Wispr Flow.
4. The agent observes the current webpage.
5. The agent interprets the goal and determines next actions.
6. The agent navigates and interacts with the website.
7. Missing information is requested conversationally.
8. The user can interrupt, correct, pause or stop execution.
9. Consequential actions require explicit approval.
10. The agent verifies and reports the actual outcome.

## 3. Functional Requirements

| ID | Requirement |
|---|---|
| FR01 | Accept dictated and typed natural-language goals |
| FR02 | Understand the currently active webpage |
| FR03 | Dynamically identify interactive elements |
| FR04 | Navigate across pages and supported websites |
| FR05 | Click buttons, links and menus |
| FR06 | Fill text, number, date and other supported fields |
| FR07 | Interact with dropdowns, checkboxes and radio buttons |
| FR08 | Read, extract and summarize webpage information |
| FR09 | Execute multi-step browser workflows |
| FR10 | Request missing or ambiguous information |
| FR11 | Support interruption during execution |
| FR12 | Accept corrections without losing unrelated context |
| FR13 | Pause, resume and cancel tasks |
| FR14 | Verify browser actions and final outcomes |
| FR15 | Recover from stale elements and changed page state |
| FR16 | Request approval for consequential actions |
| FR17 | Display execution progress and errors |
| FR18 | Handle unfamiliar websites without site-specific code |
| FR19 | Support user-controlled tab changes and new tabs |
| FR20 | Protect sensitive information and user permissions |

## 4. Example Workflows

These are examples of general capabilities, not predefined
workflows that the agent should be trained or hardcoded for.

### Information Understanding
- Explain this website's privacy policy.
- Find its refund conditions.
- Compare the pricing plans.
- Identify information relevant to a user question.

### Communication
- Find the company's contact page.
- Draft an enquiry based on the user's instructions.
- Fill the recipient, subject and message.
- Request approval before sending.

### Business Operations
- Create a CRM deal.
- Update a customer record.
- Search and filter business records.
- Fill an administrative form.

### General Web Interaction
- Find a product satisfying given requirements.
- Navigate through a multi-step registration form.
- Search a documentation website.
- Extract relevant information from a dashboard.
- Complete an application using user-provided details.

## 5. Interruption and Correction

Example:

User:
"Create a deal for Acme with a value of 50,000."

Agent:
Navigates to the appropriate form and fills known values.

User:
"Actually, change the value to 75,000."

Agent:
- Stops dispatching outdated actions.
- Updates only the intended value.
- Preserves the company name and other valid information.
- Re-observes the webpage.
- Continues from the corrected state.

The user must not need to restart the entire task.

## 6. Product Differentiation

The product's primary differentiation is the combination of:

- Voice-first browser control.
- Dynamic webpage understanding.
- Stateful goal-to-completion execution.
- Conversational information collection.
- Interruptible execution.
- Context-preserving corrections.
- Verified outcomes.
- Human approval for consequential actions.

Do not claim these individual features are unprecedented.
Demonstrate their combined usefulness and reliability.

## 7. Generalization Requirements

The core agent must not depend on:
- Website-specific CSS selectors.
- Hardcoded CRM field mappings.
- Fixed navigation sequences.
- A predefined list of supported workflows.
- Website-specific prompts as the primary execution mechanism.

Generic DOM inspection, semantic element identification,
structured reasoning and browser actions must drive execution.

Site-specific adapters may be added later only as optional
optimizations, never as the core architecture.

## 8. Non-Functional Requirements

- Low perceived interaction latency.
- Reliable task-state management.
- Minimal unnecessary LLM calls.
- Secure API key handling.
- Modular and testable components.
- Observable execution and failure states.
- Clear user control over browser actions.
- Graceful recovery when possible.

## 9. Practical Limitations

General-purpose does not mean guaranteed compatibility
with every possible website.

Potential limitations include:
- CAPTCHA and MFA.
- Restricted browser pages.
- Cross-origin iframe permissions.
- Closed shadow DOM.
- Canvas-based interfaces.
- Inaccessible custom controls.
- Anti-automation protections.
- Authentication and session expiry.

The agent must report limitations instead of pretending
a task succeeded.

Do not bypass website security controls.

## 10. Definition of Success

The same core implementation should perform materially
different tasks across unfamiliar websites without adding
site-specific workflow code.

CRM deal creation is the first controlled end-to-end
validation scenario, not the boundary of the product.

The final demonstration must include multiple task types,
different website layouts, interruption, correction,
approval and verified completion.
