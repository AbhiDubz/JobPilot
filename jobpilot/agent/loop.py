"""The agent loop.

    while not terminal and steps < budget:
        snapshot  = serialize(page)
        action    = select(profile, job, snapshot, history)   # constrained
        validate(action, snapshot)                            # reject → retry
        result    = execute(action)
        verify(action, result)
        persist_step(...)

Safety properties, enforced here and nowhere overridable:

* **Dry run defaults ON.** The gate sits immediately before the submit
  click: the form gets filled and screenshotted, the click never lands, the
  run ends ``ready_to_submit``. Turning this off is an explicit argument.
* **Step budget.** Agents loop; this one is bounded.
* **Captcha → needs_human.** Detected, never attempted.
* Consecutive invalid actions are bounded too — a flailing model is a
  failure, not an infinite retry.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

from .actions import InvalidAction, parse_wire, validate_against_snapshot
from .browser import BrowserSession
from .executor import Executor
from .llm import GeminiSelector, MalformedModelOutput, SelectionContext
from .profile import Profile
from .serializer import serialize
from .store import RunRecord, StepRecord, get_run_store

MAX_CONSECUTIVE_INVALID = 4
SCREENSHOT_DIR = Path(".jobpilot/screenshots")


def _has_fillable(snapshot) -> bool:
    return any(
        el.get("tag") in ("input", "textarea", "select")
        and not el.get("disabled")
        for el in snapshot.elements
    )


class RunConfig(BaseModel):
    apply_url: str
    job_title: str = ""
    job_company: str = ""
    job_id: Optional[str] = None
    ats: str = ""
    dry_run: bool = True
    step_budget: int = 40
    model: str = ""


class RunOutcome(BaseModel):
    run_id: str
    status: str
    steps_used: int
    reason: str = ""
    screenshot: str = ""
    invalid_actions: int = 0
    verification_failures: int = 0


def _history_line(i: int, action, outcome: str, detail: str) -> str:
    desc = action if isinstance(action, str) else action.model_dump_json()
    return f"step {i}: {desc} -> {outcome}{': ' + detail if detail else ''}"


def run_application(
    config: RunConfig,
    profile: Profile,
    session: Optional[BrowserSession] = None,
    selector: Optional[GeminiSelector] = None,
    store=None,
    adapter=None,
) -> RunOutcome:
    """Drive one application attempt. Returns when the run is terminal."""
    from ..ats import detect_adapter  # late: avoids an import cycle

    store = store if store is not None else get_run_store()
    selector = selector or GeminiSelector(model=config.model or None)

    run = store.create_run(RunRecord(
        job_id=config.job_id, ats=config.ats, apply_url=config.apply_url,
        status="running", dry_run=config.dry_run,
        step_budget=config.step_budget, model=selector.model
        if hasattr(selector, "model") else "",
    ))

    owns_session = session is None
    if owns_session:
        session = BrowserSession().__enter__()

    invalid_count = 0
    verify_fail_count = 0
    history = []
    feedback = ""
    consecutive_invalid = 0
    consecutive_scrolls = 0

    def finalize(status: str, reason: str = "", category: str = "",
                 screenshot: str = "") -> RunOutcome:
        run.status = status
        run.failure_reason = reason[:500]
        run.failure_category = category
        run.final_screenshot = screenshot
        from datetime import datetime, timezone
        run.ended_at = datetime.now(timezone.utc).isoformat()
        store.update_run(run)
        if owns_session:
            session.__exit__(None, None, None)
        return RunOutcome(
            run_id=run.id, status=status, steps_used=run.steps_used,
            reason=reason, screenshot=screenshot,
            invalid_actions=invalid_count,
            verification_failures=verify_fail_count,
        )

    try:
        session.goto(config.apply_url)
        adapter = adapter or detect_adapter(config.apply_url, session.page)
        if adapter is not None:
            run.ats = adapter.name
            prepared = adapter.prepare(session)
            if not prepared.ok:
                return finalize("failed", prepared.reason, prepared.category)
        executor = Executor(session)
        snapshot = serialize(session.page)

        step_index = 0
        while run.steps_used < config.step_budget:
            # A captcha widget merely *present* (Greenhouse renders one near
            # the submit button from page load) does not stop a dry run — the
            # gate stops us before it matters. A captcha *wall* does: captcha
            # present and nothing fillable behind it.
            if snapshot.captcha and not _has_fillable(snapshot):
                shot = session.screenshot(
                    SCREENSHOT_DIR / f"{run.id}_captcha.png")
                return finalize(
                    "needs_human",
                    "CAPTCHA wall blocks the form; not attempting it.",
                    "captcha", str(shot))

            step = StepRecord(
                run_id=run.id, step_index=step_index, url=session.page.url,
                snapshot_hash=snapshot.hash,
                snapshot=snapshot.model_dump(),
            )
            started = time.monotonic()

            # ---- select ------------------------------------------------
            try:
                raw, wire, usage = selector.select(SelectionContext(
                    profile_text=profile.to_prompt(config.job_company),
                    job_title=config.job_title,
                    job_company=config.job_company,
                    job_url=config.apply_url,
                    snapshot_text=snapshot.to_prompt(),
                    history=history,
                    feedback=feedback,
                ))
                step.raw_model_output = raw
                step.prompt_tokens = usage.prompt_tokens
                step.completion_tokens = usage.completion_tokens
            except MalformedModelOutput as exc:
                # Recoverable: feed the schema error back and re-prompt,
                # bounded by the same consecutive-invalid limit.
                invalid_count += 1
                consecutive_invalid += 1
                feedback = (
                    "your last response did not match the action schema "
                    f"({exc}); emit exactly one JSON action object")
                step.raw_model_output = exc.raw
                step.outcome = "invalid_action"
                step.error = feedback[:500]
                step.latency_ms = int((time.monotonic() - started) * 1000)
                store.add_step(step)
                history.append(_history_line(
                    step_index, "(malformed output)", "REJECTED",
                    str(exc)[:80]))
                run.steps_used += 1
                step_index += 1
                store.update_run(run)
                if consecutive_invalid >= MAX_CONSECUTIVE_INVALID:
                    return finalize(
                        "failed",
                        f"{consecutive_invalid} consecutive invalid actions",
                        "model_flailing")
                continue
            except Exception as exc:
                step.outcome = "execution_failed"
                step.error = f"model call failed: {exc}"[:500]
                step.latency_ms = int((time.monotonic() - started) * 1000)
                store.add_step(step)
                return finalize("failed", step.error, "model_error")

            feedback = ""

            # ---- validate ----------------------------------------------
            try:
                action = parse_wire(wire)
                validate_against_snapshot(
                    action, snapshot.elements, profile.upload_paths())
                if action.kind == "scroll":
                    consecutive_scrolls += 1
                    if consecutive_scrolls > 2:
                        raise InvalidAction(
                            "scrolling again is pointless: the snapshot "
                            "already contains every element on the page. "
                            "Fill a field, click a control, or finish.")
                else:
                    consecutive_scrolls = 0
                step.action = action.model_dump()
            except InvalidAction as exc:
                invalid_count += 1
                consecutive_invalid += 1
                feedback = str(exc)
                step.outcome = "invalid_action"
                step.error = feedback
                step.latency_ms = int((time.monotonic() - started) * 1000)
                store.add_step(step)
                history.append(_history_line(
                    step_index, wire.model_dump_json(exclude_none=True),
                    "REJECTED", feedback))
                run.steps_used += 1
                step_index += 1
                store.update_run(run)
                if consecutive_invalid >= MAX_CONSECUTIVE_INVALID:
                    return finalize(
                        "failed",
                        f"{consecutive_invalid} consecutive invalid actions",
                        "model_flailing")
                continue
            consecutive_invalid = 0

            # ---- terminal actions --------------------------------------
            if action.kind == "request_human":
                shot = session.screenshot(SCREENSHOT_DIR / f"{run.id}.png")
                step.latency_ms = int((time.monotonic() - started) * 1000)
                store.add_step(step)
                run.steps_used += 1
                return finalize("needs_human", action.reason,
                                "ungrounded_question", str(shot))
            if action.kind == "finish":
                shot = session.screenshot(SCREENSHOT_DIR / f"{run.id}.png")
                step.latency_ms = int((time.monotonic() - started) * 1000)
                store.add_step(step)
                run.steps_used += 1
                return finalize("ready_to_submit", action.reason, "", str(shot))

            # ---- the dry-run gate: the last thing before a submit click --
            if action.kind == "click" and adapter is not None \
                    and adapter.is_submit(snapshot.element(action.ref) or {}):
                if run.dry_run:
                    shot = session.screenshot(SCREENSHOT_DIR / f"{run.id}.png")
                    step.result = {"gated": "dry_run submit intercepted"}
                    step.latency_ms = int((time.monotonic() - started) * 1000)
                    store.add_step(step)
                    run.steps_used += 1
                    return finalize(
                        "ready_to_submit",
                        "form complete; submit gated by dry-run", "",
                        str(shot))
                if snapshot.captcha:
                    return finalize("needs_human",
                                    "CAPTCHA guards the submit.", "captcha")

            # ---- execute + verify --------------------------------------
            result = executor.execute(action, snapshot)
            step.result = result.execution.model_dump()
            step.verification = result.verification.model_dump()
            step.latency_ms = int((time.monotonic() - started) * 1000)

            if not result.execution.ok:
                step.outcome = "execution_failed"
                step.error = result.execution.error
                feedback = f"action failed to execute: {result.execution.error}"
            elif not result.verification.ok:
                verify_fail_count += 1
                step.outcome = "verification_failed"
                step.error = result.verification.detail
                feedback = (
                    "the action executed but verification failed: "
                    f"{result.verification.detail}. Try a different approach."
                )
            store.add_step(step)
            history.append(_history_line(
                step_index, action, step.outcome,
                step.error or result.verification.detail))

            run.steps_used += 1
            step_index += 1
            store.update_run(run)

            if action.kind == "click" and not run.dry_run \
                    and adapter is not None and result.execution.ok \
                    and adapter.is_submit(snapshot.element(action.ref) or {}) \
                    and result.verification.ok:
                shot = session.screenshot(SCREENSHOT_DIR / f"{run.id}.png")
                return finalize("submitted", "submit clicked and page changed",
                                "", str(shot))

            snapshot = result.snapshot_after or serialize(session.page)

        shot = session.screenshot(SCREENSHOT_DIR / f"{run.id}.png")
        return finalize("budget_exhausted",
                        f"step budget of {config.step_budget} reached", "budget",
                        str(shot))
    except Exception as exc:
        return finalize("failed", f"{type(exc).__name__}: {exc}", "crash")
