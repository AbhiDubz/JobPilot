"""Action execution and post-action verification.

The executor maps a validated action onto Playwright, catches per-action
failure, and then — the part that matters — re-reads the page to check the
action actually happened. The model's belief that its action worked is never
trusted: a Fill is verified by re-reading the element's value, a Select by
the selected option, a Click by observable change (URL, DOM, or the specific
element's state). Verification failures are recorded, counted, and fed back.
"""
from __future__ import annotations

import time
from typing import Optional

from pydantic import BaseModel

from .actions import Action
from .serializer import PageSnapshot, locator_for, serialize


class ExecutionResult(BaseModel):
    ok: bool
    error: str = ""
    duration_ms: int = 0
    url_after: str = ""


class Verification(BaseModel):
    ok: bool
    detail: str = ""


class StepResult(BaseModel):
    execution: ExecutionResult
    verification: Verification
    snapshot_after: Optional[PageSnapshot] = None


def _norm(s: Optional[str]) -> str:
    return (s or "").strip()


class Executor:
    def __init__(self, session) -> None:
        self.session = session

    # ------------------------------------------------------------ execute --
    def execute(self, action: Action, snapshot: PageSnapshot) -> StepResult:
        page = self.session.page
        start = time.monotonic()
        try:
            self._dispatch(page, action, snapshot)
            exec_result = ExecutionResult(
                ok=True,
                duration_ms=int((time.monotonic() - start) * 1000),
                url_after=page.url,
            )
        except Exception as exc:
            return StepResult(
                execution=ExecutionResult(
                    ok=False,
                    error=f"{type(exc).__name__}: {exc}"[:500],
                    duration_ms=int((time.monotonic() - start) * 1000),
                    url_after=page.url,
                ),
                verification=Verification(ok=False, detail="not executed"),
            )

        # Give the page a beat to react before re-reading it.
        try:
            page.wait_for_load_state("domcontentloaded", timeout=5_000)
            page.wait_for_timeout(250)
        except Exception:
            pass

        after = serialize(page)
        verification = self._verify(action, snapshot, after)
        return StepResult(
            execution=exec_result, verification=verification, snapshot_after=after
        )

    def _dispatch(self, page, action: Action, snapshot: PageSnapshot) -> None:
        if action.kind == "fill":
            el = snapshot.element(action.ref) or {}
            loc = locator_for(page, action.ref)
            if el.get("contenteditable"):
                loc.click()
                page.keyboard.press("Meta+A")
                page.keyboard.type(action.value)
            else:
                loc.fill(action.value)
        elif action.kind == "select":
            loc = locator_for(page, action.ref)
            try:
                loc.select_option(label=action.option)
            except Exception:
                loc.select_option(value=action.option)
        elif action.kind == "click":
            el = snapshot.element(action.ref) or {}
            loc = locator_for(page, action.ref)
            if el.get("type") in ("radio", "checkbox"):
                # ATS forms hide the real input behind a styled label, which
                # fails Playwright's actionability wait. Ladder: check() the
                # input → click its wrapping label → dispatch a click event.
                # Post-action verification re-reads `checked` either way.
                try:
                    loc.check(timeout=4_000)
                except Exception:
                    label = loc.locator("xpath=ancestor::label[1]")
                    if label.count() > 0:
                        label.first.click(timeout=4_000)
                    else:
                        loc.dispatch_event("click")
            else:
                loc.click()
        elif action.kind == "upload":
            locator_for(page, action.ref).set_input_files(action.path)
        elif action.kind == "scroll":
            delta = 900 if action.direction == "down" else -900
            page.mouse.wheel(0, delta)
        # finish / request_human execute nothing: the loop handles them.

    # ------------------------------------------------------------- verify --
    def _verify(
        self, action: Action, before: PageSnapshot, after: PageSnapshot
    ) -> Verification:
        if action.kind in ("scroll", "finish", "request_human"):
            return Verification(ok=True, detail="no verification needed")

        el_after = after.element(action.ref)

        if action.kind == "fill":
            if el_after is None:
                return Verification(
                    ok=False, detail=f"{action.ref} vanished after fill"
                )
            got = _norm(el_after.get("value"))
            want = _norm(action.value)
            # value is truncated in snapshots; compare on the stored prefix
            if got == want[: len(got)] and (got or not want):
                return Verification(ok=True, detail="value landed")
            return Verification(
                ok=False,
                detail=f"value did not land: field now holds {got[:60]!r}",
            )

        if action.kind == "select":
            if el_after is None:
                return Verification(ok=False, detail=f"{action.ref} vanished")
            got = _norm(el_after.get("value"))
            if got and (got == action.option or action.option in got):
                return Verification(ok=True, detail=f"selected {got!r}")
            # option value vs label: accept if selection is no longer empty
            el_before = before.element(action.ref) or {}
            if got and got != _norm(el_before.get("value")):
                return Verification(ok=True, detail=f"selection changed to {got!r}")
            return Verification(ok=False, detail="selection unchanged")

        if action.kind == "upload":
            if el_after is None:
                # Styled upload widgets replace the raw input with a filename
                # chip on success. Disappearance + page change = it worked.
                if before.hash != after.hash:
                    return Verification(
                        ok=True,
                        detail="upload widget replaced the input (attached)")
                return Verification(ok=False, detail=f"{action.ref} vanished")
            ok = bool(_norm(el_after.get("value")))
            return Verification(
                ok=ok, detail="file attached" if ok else "file input still empty"
            )

        if action.kind == "click":
            el_before = before.element(action.ref) or {}
            # Checkbox/radio: the element's own state is the evidence.
            if el_before.get("checked") is not None and el_after is not None:
                if el_after.get("checked") != el_before.get("checked"):
                    return Verification(ok=True, detail="toggled")
                # aria-selected items that were already true stay true
            if before.url != after.url:
                return Verification(ok=True, detail=f"navigated to {after.url}")
            if before.hash != after.hash:
                return Verification(ok=True, detail="page changed")
            if el_before.get("expanded") is not None and el_after is not None \
                    and el_after.get("expanded") != el_before.get("expanded"):
                return Verification(ok=True, detail="expanded state changed")
            return Verification(
                ok=False, detail="click produced no observable change"
            )

        return Verification(ok=False, detail=f"unknown action {action.kind}")
