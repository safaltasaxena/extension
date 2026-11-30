"""
Agent orchestrator — the Phase 3 observe → reason → act → verify loop.

Responsibilities:
  - Drive one agent task from creation to completion (or failure/cancellation).
  - Request page observations via WebSocket → extension → content script.
  - Send action proposals to the extension after safety validation.
  - Receive action results and verification evidence.
  - Pause for user input (ASK_USER) or approval (REQUEST_APPROVAL).
  - Handle interruptions, corrections and pauses (increment task version).
  - Enforce bounded execution (max steps, max consecutive failures).
  - Broadcast live progress events to the side panel via ConnectionManager.
  - Recover from stale observations, changed DOM and transient failures.
  - Never execute arbitrary JS; only validated allowlisted browser actions.

The orchestrator uses asyncio.Event objects to synchronize with the WebSocket
handler (which delivers observation/action results from the extension).

One orchestrator instance is created per task and runs as an asyncio task.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.agent.completion import CompletionDebt
from app.agent.guards import Guards
from app.agent.memory_manager import contains_false_memory_claim
from app.agent.provider import (
    BaseLLMProvider,
    ProviderRateLimitError,
    ToolCallingProvider,
    format_prioritized_observation,
    get_provider,
)
from app.agent.safety import (
    detect_injection,
    is_consequential,
    redact_observation,
    validate_action_proposal,
)
from app.agent.session_receipts import SessionReceiptStore, build_task_receipt
from app.agent.task_state import AgentDecision, AgentTaskState, InterruptionReason
from app.services.connection_manager import ConnectionManager

logger = logging.getLogger("vba.orchestrator")

# ---------------------------------------------------------------------------
# Timeouts (seconds)
# ---------------------------------------------------------------------------

OBSERVE_TIMEOUT = 15.0    # wait for extension to return observation
ACTION_TIMEOUT = 20.0     # wait for extension to return action result
SETTLE_TIMEOUT = 0.0      # adaptive settle runs inside content-script/service-worker

# ---------------------------------------------------------------------------
# Active orchestrators (task_id → Orchestrator)
# ---------------------------------------------------------------------------

_orchestrators: dict[str, "Orchestrator"] = {}


def get_orchestrator(task_id: str) -> "Orchestrator | None":
    return _orchestrators.get(task_id)


def get_active_orchestrator(tab_id: int | None = None) -> "Orchestrator | None":
    """Return the currently active non-terminal orchestrator for a tab/session."""
    for orch in reversed(list(_orchestrators.values())):
        if orch.state.superseded or orch.state.status in ("completed", "failed", "cancelled"):
            continue
        if tab_id is not None and orch.state.tab_id is not None and orch.state.tab_id != tab_id:
            continue
        return orch
    return None


def remove_orchestrator(task_id: str) -> None:
    _orchestrators.pop(task_id, None)


async def cancel_active_orchestrators(
    tab_id: int | None = None,
    exclude_task_id: str | None = None,
) -> int:
    """
    Enforce single active execution per browser session/tab by cancelling any
    prior active orchestrators before a new task starts.
    """
    to_stop: list[Orchestrator] = []
    for tid, orch in list(_orchestrators.items()):
        if exclude_task_id and tid == exclude_task_id:
            continue
        if tab_id is not None and orch.state.tab_id is not None and orch.state.tab_id != tab_id:
            continue
        if orch.state.status not in ("completed", "failed", "cancelled"):
            to_stop.append(orch)

    for orch in to_stop:
        orch.state.superseded = True
        orch.stop()
        if orch._task and not orch._task.done():
            try:
                await asyncio.wait_for(asyncio.shield(orch._task), timeout=1.0)
            except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
                pass
    return len(to_stop)


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

class Orchestrator:
    """
    Runs the observe-reason-act-verify loop for one agent task.

    Communication with the WebSocket layer:
      - Call on_observation_received(obs) when OBSERVATION_RESPONSE arrives.
      - Call on_action_result_received(result) when ACTION_RESPONSE arrives.
      - Call interrupt(reason, text) to stop / correct / pause.
      - Call resume() to unpause.
      - Call resolve_approval(approved) when user approves/rejects.
    """

    def __init__(
        self,
        state: AgentTaskState,
        manager: ConnectionManager,
        provider: BaseLLMProvider | Any | None = None,
        session_store: SessionReceiptStore | None = None,
        on_task_finished: Any | None = None,
        on_assistant_message: Any | None = None,
    ) -> None:
        self.state = state
        self.manager = manager
        self.provider = provider or get_provider()
        self.session_store = session_store
        self._on_task_finished = on_task_finished
        self._on_assistant_message = on_assistant_message
        self.state.provider_name = getattr(self.provider, "provider_name", "")
        self.state.model_name = getattr(self.provider, "model_name", "")

        # Synchronization events.
        self._obs_event = asyncio.Event()
        self._action_event = asyncio.Event()
        self._resume_event = asyncio.Event()
        self._approval_event = asyncio.Event()

        # Pending results delivered from WS callbacks.
        self._pending_obs: dict[str, Any] | None = None
        self._pending_action_result: dict[str, Any] | None = None

        # Cancellation token & in-flight model task.
        self._task: asyncio.Task | None = None
        self._model_task: asyncio.Task | None = None
        self._cancelled_broadcast = False
        self._last_compact: str | None = None
        self._last_model_obs: str | None = None
        self._last_obs_url: str | None = None
        self._last_obs_id: str | None = None
        self._last_obs_tab: int | None = None
        if not state.working_memory.original_goal:
            state.working_memory.original_goal = state.goal
        self._cached_obs: dict[str, Any] | None = None
        self._guards = Guards()
        self._debt = CompletionDebt()
        self._guard_nudge: str | None = None
        self._debt_refusal: str | None = None
        self._last_tool_output: dict[str, Any] | None = None

    # -------------------------------------------------------------------------
    # Public control interface
    # -------------------------------------------------------------------------

    def start(self) -> asyncio.Task:
        """Start the agent loop as a background asyncio task."""
        self._task = asyncio.create_task(self._run(), name=f"agent-{self.state.task_id}")
        _orchestrators[self.state.task_id] = self
        return self._task

    def interrupt(self, reason: InterruptionReason, text: str = "") -> None:
        """
        Interrupt the running loop (pause, stop, correction).

        Increments task version → stale actions are automatically dropped.
        Resumes the loop so it can process the interrupt.
        """
        logger.info("[%s] Interrupt: %s — %r", self.state.task_id, reason.value, text[:80])
        if reason == InterruptionReason.USER_PAUSE:
            # Clear before setting paused=True so a concurrent resume() cannot lose a wakeup.
            self._resume_event.clear()
            self.state.paused = True
            self.state.status = "paused"
            self.state.log("info", f"Paused by user: {text[:200]}")
        elif reason in (InterruptionReason.USER_CORRECTION,):
            self.state.increment_version(reason)
            if text:
                self.state.add_conversation("user", text)
                self.state.working_memory.latest_correction = text[:200]
            self.state.paused = False  # keep running with new version
        else:
            self.state.increment_version(reason)

        self.state.touch()
        self._cached_obs = None  # force fresh observation after any interruption
        self._pending_one_shot_approval = None
        # Cancel any in-flight model reasoning so corrections/pauses take effect immediately.
        if self._model_task and not self._model_task.done():
            self._model_task.cancel()
        # Unblock any waiting event so the loop can re-evaluate.
        self._obs_event.set()
        self._action_event.set()
        if reason != InterruptionReason.USER_PAUSE:
            self._resume_event.set()
        self._approval_event.set()

    def stop(self) -> None:
        """Cancel the task immediately."""
        self.state.cancelled = True
        self.state.status = "cancelled"
        self.state.log("info", "Task cancelled by user.")
        self.state.touch()
        if self._model_task and not self._model_task.done():
            self._model_task.cancel()
        if self._task:
            self._task.cancel()
        # Wake up any blocked waits.
        self._obs_event.set()
        self._action_event.set()
        self._resume_event.set()
        self._approval_event.set()

    def resume(self) -> None:
        """Resume a paused task."""
        if self.state.paused:
            self.state.paused = False
            self.state.status = "running"
            self.state.log("info", "Resumed by user.")
            self._resume_event.set()

    def add_user_message(self, text: str) -> None:
        """Add a user message (correction / clarification / new info)."""
        self.interrupt(InterruptionReason.USER_CORRECTION, text)

    def resolve_approval(self, approved: bool) -> bool:
        """
        Approve or reject the pending consequential action.

        Returns False if no approval is pending or version has changed.
        """
        ok = self.state.resolve_approval(approved)
        if ok:
            self._approval_event.set()
        return ok

    # -------------------------------------------------------------------------
    # WebSocket delivery hooks (called by ws.py on incoming messages)
    # -------------------------------------------------------------------------

    def on_observation_received(self, obs: dict[str, Any]) -> None:
        """Deliver a fresh observation from the extension."""
        self._pending_obs = obs
        self._obs_event.set()

    def on_action_result_received(self, result: dict[str, Any]) -> None:
        """Deliver an action result from the extension."""
        self._pending_action_result = result
        self._action_event.set()

    # -------------------------------------------------------------------------
    # Main loop
    # -------------------------------------------------------------------------

    async def _run(self) -> None:
        """
        The observe → reason → act → verify loop.

        Exits on: completion, failure, cancellation, max_steps exceeded.
        """
        state = self.state
        state.status = "running"
        state.touch()

        await self._broadcast_event("TASK_RUNNING", "Agent started.", state.status)
        state.log("info", f"Agent started. Goal: {state.goal[:100]}")

        try:
            while not state.cancelled:
                # ── Safety cap ───────────────────────────────────────────
                if state.step_count >= state.max_steps:
                    await self._fail("Maximum steps reached without completing the goal.")
                    return

                if state.consecutive_failures >= state.max_consecutive_failures:
                    await self._fail(
                        f"Too many consecutive failures ({state.consecutive_failures}). "
                        "The agent cannot recover without user guidance."
                    )
                    return

                # ── Pause ────────────────────────────────────────────────
                if state.paused:
                    await self._broadcast_event("TASK_PAUSED", "Task paused. Click Resume or send a message.", "paused")
                    if state.paused and not state.cancelled:
                        await self._resume_event.wait()
                    if state.cancelled:
                        return
                    if not state.paused:
                        await self._broadcast_event("TASK_RUNNING", "Task resumed.", "running")
                    continue

                # ── Observe ──────────────────────────────────────────────
                loop_version = state.version
                if self._cached_obs is not None:
                    obs = self._cached_obs
                    self._cached_obs = None
                else:
                    obs = await self._request_observation()
                    if state.cancelled:
                        return
                    if state.paused or state.version != loop_version:
                        continue
                    if obs is None:
                        state.consecutive_failures += 1
                        state.log("warning", "Observation timed out or failed.")
                        await self._broadcast_event(
                            "TASK_WARNING", "Could not observe the page. Retrying…", state.status
                        )
                        await asyncio.sleep(2)
                        continue
                    self._debt.bump_observation(state.tab_id)

                # Apply observation to state.
                obs = redact_observation(obs)
                state.current_observation = obs.get("structured", {})
                obs_id = str(obs.get("observationId") or obs.get("compact", "")[:20])
                state.current_observation_id = obs_id
                page_url = (state.current_observation or {}).get("page", {}).get("url")

                # Injection check on page content.
                compact = obs.get("compact", "")
                if detect_injection(compact):
                    state.log("warning", "Potential prompt injection detected in page observation.")
                    # Do NOT block execution — just log. The structural separation is the defence.

                # Prioritize form controls & goal-relevant elements so long navs never
                # crowd out forms or footer/section links (e.g. Privacy Policy, References).
                model_obs_text = format_prioritized_observation(obs, goal=state.goal)
                obs_unchanged = self._last_compact is not None and compact == self._last_compact
                prev_model_obs = self._last_model_obs
                prev_obs_url = self._last_obs_url
                prev_obs_id = self._last_obs_id
                prev_obs_tab = self._last_obs_tab
                self._last_compact = compact
                self._last_model_obs = model_obs_text
                self._last_obs_url = page_url
                self._last_obs_id = obs_id
                self._last_obs_tab = state.tab_id

                # Keep structured working memory synchronized.
                wm = state.working_memory
                wm.current_url = page_url or ""
                wm.current_tab_id = state.tab_id
                wm.user_values = dict(state.collected_values)
                wm.completed_steps = [
                    f"{a['action'].get('type','?')}:{a['status']}"
                    for a in state.completed_actions[-6:]
                ]

                # ── Reason ───────────────────────────────────────────────
                state.step_count += 1
                call_version = state.version

                task_context = {
                    "collected_values": state.collected_values,
                    "missing_values": state.missing_values,
                    "completed_actions": wm.completed_steps[-4:],
                    "corrections": [
                        m.message for m in state.logs[-10:]
                        if "Correction:" in m.message
                    ],
                    "obs_id": obs_id,
                    "page_url": page_url,
                    "tab_id": state.tab_id,
                    "prev_obs_text": prev_model_obs,
                    "prev_obs_id": prev_obs_id,
                    "prev_obs_url": prev_obs_url,
                    "prev_obs_tab": prev_obs_tab,
                    "observation_unchanged": obs_unchanged,
                    "working_memory": wm.to_prompt_summary(),
                    "guard_nudge": self._guard_nudge,
                    "debt_refusal": self._debt_refusal,
                    "last_tool_output": self._last_tool_output,
                }
                self._guard_nudge = None
                self._debt_refusal = None
                self._last_tool_output = None

                try:
                    self._model_task = asyncio.create_task(
                        self._call_model(model_obs_text, task_context)
                    )
                    decision, usage = await self._model_task
                except asyncio.CancelledError:
                    if state.cancelled:
                        raise
                    state.log("info", "In-flight reasoning interrupted.")
                    continue
                except ProviderRateLimitError as exc:
                    logger.warning("[%s] Rate limit / quota pause: %s", state.task_id, exc)
                    state.log("warning", f"Paused due to rate limit: {str(exc)[:200]}")
                    self._resume_event.clear()
                    state.paused = True
                    state.status = "paused"
                    if exc.quota_exhausted:
                        ui_msg = (
                            f"Quota exhausted on {exc.provider} ({exc.model}). "
                            "Task paused — click Resume once quota resets."
                        )
                    elif exc.retry_after is not None:
                        ui_msg = (
                            f"Rate limit reached on {exc.provider} ({exc.model}). "
                            f"Wait ~{int(round(exc.retry_after))}s, then click Resume."
                        )
                    else:
                        ui_msg = (
                            f"Rate limit reached on {exc.provider} ({exc.model}). "
                            "Task paused — click Resume to retry."
                        )
                    await self._broadcast_event(
                        "TASK_WARNING",
                        ui_msg,
                        "paused",
                        payload={
                            "rate_limit": True,
                            "quota_exhausted": exc.quota_exhausted,
                            "retry_after": exc.retry_after,
                            "provider": exc.provider,
                            "model": exc.model,
                        },
                    )
                    continue
                except Exception as exc:
                    logger.warning("[%s] Model call failed: %s", state.task_id, exc)
                    state.consecutive_failures += 1
                    state.log("warning", f"Model error: {str(exc)[:200]}")
                    await self._broadcast_event(
                        "TASK_WARNING",
                        f"Reasoning failed: {str(exc)[:120]}. Retrying…",
                        state.status,
                    )
                    await asyncio.sleep(2)
                    continue
                finally:
                    self._model_task = None

                # Record actual usage and provider/model metadata.
                state.record_model_usage(
                    usage.get("provider") or getattr(self.provider, "provider_name", ""),
                    usage.get("model") or getattr(self.provider, "model_name", ""),
                    usage,
                )

                # Revalidate state after awaited model call.
                if state.cancelled:
                    return
                if state.version != call_version:
                    state.log(
                        "info",
                        f"Discarding stale model decision (v{call_version} != v{state.version}).",
                    )
                    continue
                if state.paused:
                    state.log("info", "Task paused during reasoning; holding execution.")
                    continue

                state.log(
                    "info",
                    f"Decision: {decision.get('decision')} — {decision.get('reason_summary', '')[:100]}",
                    tokens_in=usage.get("tokens_in", 0),
                    tokens_out=usage.get("tokens_out", 0),
                )

                # ── Validate decision ─────────────────────────────────────
                ok, err = validate_action_proposal(decision)
                if not ok:
                    state.consecutive_failures += 1
                    state.log("warning", f"Invalid model proposal: {err}")
                    await self._broadcast_event("TASK_WARNING", f"Invalid proposal: {err}", state.status)
                    continue

                # ── Dispatch decision ─────────────────────────────────────
                d = decision.get("decision")

                if d == AgentDecision.REOBSERVE:
                    self._cached_obs = None
                    await self._broadcast_event(
                        "TASK_PROGRESS",
                        decision.get("reason_summary", "Re-observing page…"),
                        state.status,
                    )
                    continue

                elif d == AgentDecision.ASK_USER:
                    question = decision.get("question", "What should I do next?")
                    state.status = "waiting_for_input"
                    state.add_conversation("agent", question)
                    await self._broadcast_event(
                        "TASK_QUESTION",
                        question,
                        state.status,
                        payload={"question": question},
                    )
                    # The loop waits; user message arrives via add_user_message().
                    self._resume_event.clear()
                    await self._resume_event.wait()
                    if state.cancelled:
                        return
                    # Feed user reply back as tool result for multi-turn.
                    last_user = next(
                        (t["text"] for t in reversed(state.conversation) if t["role"] == "user"),
                        "",
                    )
                    if last_user:
                        state.working_memory.clarifications.append(last_user[:200])
                    if isinstance(self.provider, ToolCallingProvider):
                        self.provider.record_tool_result(
                            json.dumps({"user_response": last_user[:500]})
                        )
                    if not state.paused:
                        state.status = "running"
                    continue

                elif d == AgentDecision.REQUEST_APPROVAL:
                    await self._handle_approval_request(decision)
                    if state.cancelled:
                        return
                    continue

                elif d == AgentDecision.ACT:
                    guard_stop = await self._handle_act(decision, obs)
                    if state.cancelled:
                        return
                    if guard_stop:
                        await self._fail(guard_stop)
                        return
                    continue

                elif d == AgentDecision.COMPLETE:
                    # Truthful completion guard: reject COMPLETE if a recent write failed
                    # or unverified mutation debt remains.
                    if state.consecutive_failures > 0:
                        await self._fail(
                            "Cannot complete task: previous action failed without verified recovery."
                        )
                        return
                    refusal = self._debt.refusal_reason()
                    if refusal:
                        self._debt_refusal = refusal
                        self._cached_obs = None
                        state.log("warning", refusal)
                        if isinstance(self.provider, ToolCallingProvider):
                            self.provider.record_tool_result(
                                json.dumps({"completed": False, "error": refusal})
                            )
                        await self._broadcast_event("TASK_WARNING", refusal, state.status)
                        continue
                    await self._complete(
                        decision.get("reason_summary", "Task completed."),
                        answer_type=decision.get("answer_type", "action_confirmation"),
                        user_answer=decision.get("answer"),
                    )
                    return

                elif d == AgentDecision.FAIL:
                    await self._fail(decision.get("failure_reason", "Task failed."))
                    return

        except asyncio.CancelledError:
            logger.info("[%s] Agent task cancelled.", state.task_id)
            await self._broadcast_cancelled()
        except Exception as exc:
            logger.exception("[%s] Unexpected orchestrator error: %s", state.task_id, exc)
            state.status = "failed"
            await self._broadcast_event("TASK_FAILED", f"Unexpected error: {str(exc)[:200]}", "failed")
        finally:
            if state.cancelled and not self._cancelled_broadcast:
                await self._broadcast_cancelled()
            remove_orchestrator(state.task_id)

    # -------------------------------------------------------------------------
    # Model call helper
    # -------------------------------------------------------------------------

    async def _call_model(
        self,
        compact: str,
        task_context: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, int]]:
        """Call provider.generate_decision directly (it is async-safe)."""
        state = self.state
        return await self.provider.generate_decision(
            goal=state.goal,
            observation_compact=compact,
            task_context=task_context,
            conversation=state.conversation,
            task_version=state.version,
        )

    # -------------------------------------------------------------------------
    # Observation request
    # -------------------------------------------------------------------------

    async def _request_observation(self) -> dict[str, Any] | None:
        """
        Request a page observation from the extension via WebSocket.

        Returns the observation dict, or None on timeout/cancellation.
        """
        state = self.state
        self._obs_event.clear()
        self._pending_obs = None

        await self.manager.broadcast({
            "type": "AGENT_OBSERVE",
            "task_id": state.task_id,
            "tab_id": state.tab_id,
            "task_version": state.version,
        })

        try:
            await asyncio.wait_for(self._obs_event.wait(), timeout=OBSERVE_TIMEOUT)
        except asyncio.TimeoutError:
            return None

        if state.cancelled:
            return None

        return self._pending_obs

    # -------------------------------------------------------------------------
    # Action dispatch
    # -------------------------------------------------------------------------

    def _consume_one_shot_approval(
        self,
        action_type: str,
        page_url: str | None,
        obs_id: str | None,
        reason: str,
        element_label: str | None,
    ) -> bool:
        """
        Verify and consume a model-initiated one-shot approval.
        Bound to exact task version, observation ID, page URL/target, and action category.
        """
        pending = getattr(self, "_pending_one_shot_approval", None)
        if not pending:
            return False
        if pending.get("version") != self.state.version:
            self._pending_one_shot_approval = None
            return False
        if pending.get("obs_id") and obs_id and pending["obs_id"] != obs_id:
            return False
        if pending.get("page_url") and (page_url or "") != pending["page_url"]:
            return False
        target = (pending.get("target") or "").strip().lower()
        if target.startswith(("http://", "https://")) and page_url:
            from urllib.parse import urlparse
            if urlparse(target).netloc != urlparse(page_url).netloc:
                return False
        # Prevent cross-category escalation (e.g. approved 'submit' used for 'delete'/'purchase')
        approved_text = pending.get("reason", "")
        proposed_text = f"{action_type} {reason} {element_label or ''}".lower()
        for risk_kw in ("delete", "remove", "purchase", "buy", "pay", "transfer", "wire"):
            if risk_kw in proposed_text and risk_kw not in approved_text:
                return False
        self._pending_one_shot_approval = None
        return True

    async def _handle_act(self, decision: dict[str, Any], obs: dict[str, Any]) -> str | None:
        """
        Validate and dispatch a single action or bounded action batch from an ACT decision.

        Returns a fatal guard-stop reason string if Guards halt the run, else None.
        """
        state = self.state
        dispatch_version = state.version
        batch = decision.get("actions") or [decision.get("action", {})]
        reason = decision.get("reason_summary", "")
        current_obs = obs

        for idx, raw_action in enumerate(batch):
            if state.cancelled or state.paused or state.version != dispatch_version:
                return None

            action = dict(raw_action)
            action_type = action.get("type") or action.get("action", "")
            page_url = (current_obs.get("structured") or {}).get("page", {}).get("url") if current_obs else None
            obs_id = action.get("observationId") or state.current_observation_id
            if idx > 0 and state.current_observation_id:
                # Keep observationId fresh across sequential non-navigating field updates in a batch.
                obs_id = state.current_observation_id
                action["observationId"] = obs_id

            # Resolve target element metadata for consequential check (independent of model text).
            ref = action.get("ref")
            element_label = None
            target_el = None
            if ref is not None and current_obs:
                for el in (current_obs.get("structured") or {}).get("elements", []):
                    if el.get("ref") == ref:
                        target_el = el
                        element_label = el.get("label", "")
                        break

            # Per-action consequential approval gate (bound to action, target, obs, and version).
            approval_sig = f"{action_type}:{ref}:{page_url or ''}"
            consequential = is_consequential(action_type, reason, page_url, element_label, element=target_el)
            one_shot_approved = (
                consequential
                and self._consume_one_shot_approval(action_type, page_url, obs_id, reason, element_label)
            )
            if one_shot_approved:
                pass
            elif (
                approval_sig not in state.approved_signatures
                and consequential
            ):
                payload = {
                    "action": action_type,
                    "ref": ref,
                    "observationId": obs_id,
                    "params": action.get("params", {}),
                }
                if element_label:
                    payload["element"] = element_label
                approval = state.request_approval(
                    action_type=action_type,
                    payload=payload,
                    reason=reason,
                    target=page_url or "",
                    observation_id=obs_id,
                    action=dict(action),
                )
                await self._broadcast_event(
                    "TASK_APPROVAL_REQUIRED",
                    f"Approval required: {reason}",
                    state.status,
                    payload={
                        "approval": {
                            "action_type": action_type,
                            "reason": reason,
                            "target": page_url or "",
                            "observation_id": obs_id,
                            "payload": payload,
                        }
                    },
                )
                self._approval_event.clear()
                await self._approval_event.wait()
                if state.cancelled or state.paused:
                    return None
                if (
                    not approval.approved
                    or state.version != approval.task_version
                    or approval.action != action
                    or approval.target != (page_url or "")
                    or approval.observation_id != obs_id
                ):
                    if isinstance(self.provider, ToolCallingProvider):
                        self.provider.record_tool_result(
                            json.dumps({"approved": False, "note": "Action not approved or stale."})
                        )
                    await self._broadcast_event(
                        "TASK_PROGRESS", "Action not approved or stale. Replanning…", "running"
                    )
                    if not state.paused and not state.cancelled:
                        state.status = "running"
                    return None
                state.approved_signatures.add(approval_sig)

            # Revalidate immediately before dispatch.
            if state.cancelled or state.paused or state.version != dispatch_version:
                return None

            step_label = f"{reason} ({idx + 1}/{len(batch)})" if len(batch) > 1 else reason
            await self._broadcast_event("TASK_PROGRESS", f"→ {step_label}", state.status)

            self._action_event.clear()
            self._pending_action_result = None
            state.pending_action = action

            await self.manager.broadcast({
                "type": "AGENT_EXECUTE",
                "task_id": state.task_id,
                "tab_id": state.tab_id,
                "task_version": dispatch_version,
                "action": {
                    "action": action_type,
                    "ref": action.get("ref"),
                    "observationId": action.get("observationId"),
                    "params": action.get("params", {}),
                },
            })

            try:
                await asyncio.wait_for(self._action_event.wait(), timeout=ACTION_TIMEOUT)
            except asyncio.TimeoutError:
                state.pending_action = None
                state.consecutive_failures += 1
                self._cached_obs = None
                verdict = self._guards.record(action, "failed", "unknown")
                self._debt.record(action, "failed", state.tab_id, "unknown", False)
                state.log("warning", f"Action {action_type} timed out.")
                await self._broadcast_event(
                    "TASK_WARNING", f"Action '{action_type}' timed out. Reobserving…", state.status
                )
                return verdict.stop

            # Reconcile already-dispatched action even if interrupted/paused/cancelled.
            result = self._pending_action_result
            state.pending_action = None
            if result is not None:
                action_status = result.get("status", "failed")
                verification = result.get("verification") or {}
                verified_flag = verification.get("verified") if isinstance(verification, dict) else None
                verified_msg = self._extract_verification_text(verification)
                if verified_flag is False and action_status == "verified":
                    action_status = "failed"
                effect = result.get("effect") or {}
                effect_verdict = effect.get("verdict") or (
                    "changed" if verified_flag is True else ("none" if verified_flag is False else "unknown")
                )
                effect_signals = effect.get("signals") if isinstance(effect, dict) else None
                action_with_meta = dict(action)
                if element_label and not action_with_meta.get("element"):
                    action_with_meta["element"] = element_label
                state.record_action(action_with_meta, action_status, verified_msg)
            else:
                action_status = "cancelled" if state.cancelled else "failed"
                verified_flag = False
                verified_msg = None
                effect_verdict = "unknown"
                effect_signals = None

            verdict = self._guards.record(action, action_status, effect_verdict, effect_signals)
            self._debt.record(action, action_status, state.tab_id, effect_verdict, verified_flag)
            if verdict.nudge:
                self._guard_nudge = verdict.nudge
            if verdict.stop:
                return verdict.stop

            if state.cancelled or state.paused or state.version != dispatch_version:
                state.log("info", f"Reconciled in-flight action '{action_type}' ({action_status}) after state change.")
                return None

            # Track new-tab switches (e.g. target="_blank" link opened a new tab).
            if isinstance(result, dict) and result.get("newTabId"):
                state.tab_id = int(result["newTabId"])
                state.log("info", f"Switched tracking to new tab {state.tab_id}.")

            # Reuse valid post-action observation to avoid a redundant AGENT_OBSERVE roundtrip.
            returned_obs = (result or {}).get("observation")
            if isinstance(returned_obs, dict) and (returned_obs.get("compact") or returned_obs.get("structured")):
                current_obs = redact_observation(returned_obs)
                self._cached_obs = current_obs
                if current_obs.get("observationId"):
                    state.current_observation_id = str(current_obs["observationId"])
            else:
                self._cached_obs = None

            # Capture on-demand discovery/reading tool output & working memory.
            if action_type in ("find_elements", "read_page", "get_links", "extract") and isinstance(result, dict) and result.get("result"):
                self._last_tool_output = {"tool": action_type, "data": result["result"]}
            elif action_type == "click" and isinstance(result, dict) and (result.get("effect") or {}).get("verdict") == "no_change":
                self._last_tool_output = {
                    "tool": "click_feedback",
                    "note": (
                        f"Click on ref={ref} ({element_label or 'element'}) produced NO URL or DOM change. "
                        "Do NOT click the same ref again; use get_links/find_elements or scroll to find another element."
                    ),
                }
            if action_type in ("fill", "select") and action_status in ("verified", "executed") and element_label:
                state.collected_values[element_label] = (action.get("params") or {}).get("value")

            if action_status == "stale":
                state.log("warning", "Stale observation — will reobserve.")
                self._cached_obs = None
                if isinstance(self.provider, ToolCallingProvider):
                    self.provider.record_tool_result(json.dumps({"status": "stale", "note": "Page changed. Reobserving."}))
                await self._broadcast_event("TASK_WARNING", "Page changed. Reobserving…", state.status)
                return None

            if action_status in ("failed", "unsupported"):
                err = (result or {}).get("error", "")
                logger.warning("[%s] Action '%s' %s: %s", state.task_id, action_type, action_status, err[:200])
                state.log("warning", f"Action failed: {err[:200]}")
                if isinstance(self.provider, ToolCallingProvider):
                    self.provider.record_tool_result(json.dumps({
                        "status": action_status, "error": err[:300],
                    }))
                await self._broadcast_event(
                    "TASK_WARNING",
                    f"Action '{action_type}' failed: {err[:100]}",
                    state.status,
                )
                return None

            # Success (only when verification did not explicitly return False).
            if verified_flag is False:
                state.consecutive_failures += 1
                fail_detail = f"Verification failed ({action_type}): {verified_msg or 'state did not match'}"
                state.log("warning", fail_detail[:200])
                if isinstance(self.provider, ToolCallingProvider):
                    self.provider.record_tool_result(json.dumps({
                        "status": "failed",
                        "verified": False,
                        "detail": str(fail_detail)[:200],
                    }))
                await self._broadcast_event("TASK_WARNING", str(fail_detail)[:120], state.status)
                return None

            state.consecutive_failures = 0
            evidence = str(verified_msg) if verified_msg is not None else f"{action_type} → {action_status}"
            state.verification_evidence.append(evidence)
            await self._broadcast_event("TASK_PROGRESS", f"✓ {evidence}", state.status)

            # Feed tool result back to provider for multi-turn conversation.
            if isinstance(self.provider, ToolCallingProvider):
                after_url = (current_obs.get("structured") or {}).get("page", {}).get("url") if current_obs else page_url
                result_summary = json.dumps({
                    "status": action_status,
                    "verified": verified_flag,
                    "effect": effect_verdict,
                    "url": after_url,
                    "detail": str(evidence)[:200],
                })[:2000]
                logger.info("[%s] Tool result: %s", state.task_id, result_summary)
                self.provider.record_tool_result(result_summary)

            # Batch stopping policy (adapted from nanobrowser stopsBatch):
            # Navigation, new tab, or click with no observed effect halts the batch;
            # ordinary field updates (fill/select/check/uncheck) continue.
            navigating = bool(((result or {}).get("result") or {}).get("navigating"))
            if navigating or action_type in ("navigate", "switch_tab"):
                return None
            if action_type == "click" and effect_verdict == "none":
                return None

        if SETTLE_TIMEOUT > 0:
            await asyncio.sleep(SETTLE_TIMEOUT)
        return None

    # -------------------------------------------------------------------------
    # Approval request (non-ACT path — model explicitly requests approval)
    # -------------------------------------------------------------------------

    async def _handle_approval_request(self, decision: dict[str, Any]) -> None:
        """Handle REQUEST_APPROVAL decision from the model."""
        state = self.state
        reason = decision.get("approval_reason", "Approval required.")
        target = decision.get("approval_target", "")
        payload = decision.get("approval_payload", {})

        approval = state.request_approval(
            action_type="submit",
            payload=payload,
            reason=reason,
            target=target,
        )
        await self._broadcast_event(
            "TASK_APPROVAL_REQUIRED",
            reason,
            state.status,
            payload={"approval": {
                "action_type": "submit",
                "reason": reason,
                "target": target,
                "payload": payload,
            }},
        )
        self._approval_event.clear()
        await self._approval_event.wait()
        if state.cancelled:
            return
        if not approval.approved:
            state.status = "running"
            if isinstance(self.provider, ToolCallingProvider):
                self.provider.record_tool_result(json.dumps({"approved": False, "note": "User rejected the action."}))
            await self._broadcast_event("TASK_PROGRESS", "Action rejected. Replanning…", "running")
            return

        # Record approval so the model does not re-request approval for the same step.
        if isinstance(self.provider, ToolCallingProvider):
            self.provider.record_tool_result(json.dumps({"approved": True, "note": "User approved. Execute now."}))
        state.approved_signatures.add(f"req:{target}:{reason[:80]}")
        state.working_memory.authorized_actions.append(f"{reason[:80]} ({target[:60]})")
        state.add_conversation("system", f"User explicitly approved: {reason} (target={target}). Execute it now without asking again.")
        if isinstance(decision.get("action"), dict):
            await self._handle_act({"decision": "ACT", "action": decision["action"], "reason_summary": reason}, self.state.current_observation or {})
        else:
            # Bind one-shot approval to exact version, target, page URL, observation ID, and reason.
            self._pending_one_shot_approval = {
                "version": state.version,
                "target": target,
                "page_url": self._last_obs_url or "",
                "obs_id": state.current_observation_id,
                "reason": reason.lower(),
                "payload": dict(payload) if isinstance(payload, dict) else {},
            }

    # -------------------------------------------------------------------------
    # Completion / failure helpers
    # -------------------------------------------------------------------------

    @staticmethod
    def _extract_verification_text(verification: Any) -> str | None:
        """Type-safe extraction of verification detail without crashing on bool/int."""
        if not isinstance(verification, dict):
            return None
        detail = verification.get("detail")
        if detail is not None and str(detail).strip():
            return str(detail)
        raw_actual = verification.get("actual")
        if raw_actual is not None:
            return str(raw_actual)
        return None

    def _record_session_receipt(self, outcome: str):
        receipt = build_task_receipt(
            self.state,
            outcome=outcome,
            final_url=self._last_obs_url or self.state.tab_url,
        )
        if self.session_store is not None:
            self.session_store.record_task(receipt)
        return receipt

    async def _notify_finished(
        self,
        outcome: str,
        receipt: Any,
        answer: str | None = None,
        answer_type: str | None = None,
        failure_reason: str | None = None,
    ) -> None:
        if self._on_task_finished is not None:
            try:
                await self._on_task_finished(self.state, receipt, outcome, answer, answer_type, failure_reason)
            except Exception as exc:
                logger.warning("[%s] Persistence hook failed: %s", self.state.task_id, exc)

    async def _complete(
        self,
        message: str,
        answer_type: str = "action_confirmation",
        user_answer: str | None = None,
    ) -> None:
        self.state.status = "completed"
        display_text = (user_answer or message).strip()
        if contains_false_memory_claim(display_text):
            logger.warning("[%s] Blocked false memory-mutation claim in browser agent output.", self.state.task_id)
            display_text = (
                "Note: Webpage content cannot create, update, or delete your saved memories. "
                "No changes were made to your saved memories."
            )
            message = display_text
            answer_type = "direct_answer"
        self.state.log("info", f"Completed: {message[:200]}")
        self.state.add_conversation("agent", f"✓ {display_text}")
        receipt = self._record_session_receipt("success")
        await self._notify_finished("success", receipt, answer=display_text, answer_type=answer_type)
        await self._broadcast_event(
            "TASK_COMPLETED",
            display_text,
            "completed",
            payload={
                "outcome": "success",
                "summary": message,
                "answer": display_text,
                "answer_type": answer_type,
                "evidence": self.state.verification_evidence[-5:],
            },
        )

    async def _fail(self, reason: str) -> None:
        self.state.status = "failed"
        self.state.log("error", f"Failed: {reason[:200]}")
        self.state.add_conversation("agent", f"✗ {reason}")
        receipt = self._record_session_receipt("failure")
        await self._notify_finished("failed", receipt, answer=reason, answer_type="error", failure_reason=reason)
        await self._broadcast_event(
            "TASK_FAILED",
            reason,
            "failed",
            payload={"outcome": "failure", "answer_type": "error", "answer": reason},
        )

    async def _broadcast_cancelled(self) -> None:
        """Emit TASK_CANCELLED once when the task is cancelled."""
        if self._cancelled_broadcast:
            return
        self._cancelled_broadcast = True
        self.state.status = "cancelled"
        outcome = "partial" if self.state.completed_actions else "cancelled"
        receipt = self._record_session_receipt(outcome)
        await self._notify_finished(outcome, receipt, answer="Task was cancelled.", answer_type="partial" if outcome == "partial" else "error")
        await self._broadcast_event("TASK_CANCELLED", "Task was cancelled.", "cancelled")

    # -------------------------------------------------------------------------
    # Event broadcasting
    # -------------------------------------------------------------------------

    async def _broadcast_event(
        self,
        event_type: str,
        message: str,
        status: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        """Broadcast a sequenced task event to all connected side panels."""
        merged_payload = dict(payload or {})
        if self.state.conversation_id and "conversation_id" not in merged_payload:
            merged_payload["conversation_id"] = self.state.conversation_id
        if event_type == "TASK_QUESTION" and message and self._on_assistant_message is not None:
            try:
                await self._on_assistant_message(self.state, message, "clarification", "clarification")
            except Exception as exc:
                logger.warning("[%s] Clarification persistence failed: %s", self.state.task_id, exc)
        event = self.state.record_event({
            "type": event_type,
            "task_id": self.state.task_id,
            "version": self.state.version,
            "status": status,
            "message": message,
            "payload": merged_payload,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        try:
            await self.manager.broadcast(event)
        except Exception as exc:
            logger.warning("[%s] Broadcast failed: %s", self.state.task_id, exc)
