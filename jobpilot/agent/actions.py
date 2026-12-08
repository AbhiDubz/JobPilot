"""Typed action space.

Two layers on purpose:

* ``WireAction`` is the flat schema Gemini is constrained to via structured
  output. One ``op`` discriminator plus optional fields keeps the JSON schema
  simple enough that constrained decoding never fights a nested union.
* The ``Action`` union is what the rest of the system consumes. ``parse_wire``
  converts one to the other and is validation layer one: an op missing its
  required fields never reaches the executor.

Validation layer two (``validate_against_snapshot``) checks the action against
the page as it exists right now: the ref must be in the snapshot the model was
shown, a select option must be one that was offered, an upload path must be a
file the profile registered. The model never invents a target the page didn't
offer — that is the closed-action-space property everything else leans on.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Literal, Optional, Union

from pydantic import BaseModel, Field

# --------------------------------------------------------------- wire ----

OpName = Literal[
    "fill", "select", "click", "upload", "scroll", "finish", "request_human"
]


class WireAction(BaseModel):
    """Exactly what the model emits. Flat on purpose."""

    op: OpName
    ref: Optional[str] = Field(
        None, description="Element ref from the page snapshot, e.g. 'e7'."
    )
    value: Optional[str] = Field(
        None, description="Text for fill; must be grounded in the profile."
    )
    option: Optional[str] = Field(
        None, description="For select: one of the options offered, verbatim."
    )
    path: Optional[str] = Field(
        None, description="For upload: a file path listed in the profile."
    )
    direction: Optional[Literal["up", "down"]] = None
    reason: Optional[str] = Field(
        None, description="For finish/request_human: why, in one sentence."
    )


# -------------------------------------------------------------- typed ----


class Fill(BaseModel):
    kind: Literal["fill"] = "fill"
    ref: str
    value: str


class Select(BaseModel):
    kind: Literal["select"] = "select"
    ref: str
    option: str


class Click(BaseModel):
    kind: Literal["click"] = "click"
    ref: str


class Upload(BaseModel):
    kind: Literal["upload"] = "upload"
    ref: str
    path: str


class Scroll(BaseModel):
    kind: Literal["scroll"] = "scroll"
    direction: Literal["up", "down"]


class Finish(BaseModel):
    kind: Literal["finish"] = "finish"
    reason: str


class RequestHuman(BaseModel):
    kind: Literal["request_human"] = "request_human"
    reason: str


Action = Union[Fill, Select, Click, Upload, Scroll, Finish, RequestHuman]

TERMINAL_KINDS = {"finish", "request_human"}


class InvalidAction(ValueError):
    """The model emitted something we refuse to execute. The message is fed
    back to the model on the retry, so make it say what to do differently."""


# --------------------------------------------------------- conversion ----


def parse_wire(wire: WireAction) -> Action:
    op = wire.op
    if op == "fill":
        if not wire.ref or wire.value is None:
            raise InvalidAction("fill requires both 'ref' and 'value'.")
        if len(wire.value) > 5000:
            raise InvalidAction("fill value too long (5000 char cap).")
        return Fill(ref=wire.ref, value=wire.value)
    if op == "select":
        if not wire.ref or not wire.option:
            raise InvalidAction("select requires both 'ref' and 'option'.")
        return Select(ref=wire.ref, option=wire.option)
    if op == "click":
        if not wire.ref:
            raise InvalidAction("click requires 'ref'.")
        return Click(ref=wire.ref)
    if op == "upload":
        if not wire.ref or not wire.path:
            raise InvalidAction("upload requires both 'ref' and 'path'.")
        return Upload(ref=wire.ref, path=wire.path)
    if op == "scroll":
        if wire.direction not in ("up", "down"):
            raise InvalidAction("scroll requires direction 'up' or 'down'.")
        return Scroll(direction=wire.direction)
    if op == "finish":
        return Finish(reason=wire.reason or "form complete")
    if op == "request_human":
        if not wire.reason:
            raise InvalidAction(
                "request_human requires a 'reason' naming the exact question "
                "you cannot answer from the profile."
            )
        return RequestHuman(reason=wire.reason)
    raise InvalidAction(f"Unknown op {op!r}.")


# --------------------------------------------------- snapshot validation ----

FILLABLE_INPUT_TYPES = {
    "", "text", "email", "tel", "url", "number", "search", "password", "date",
}


def validate_against_snapshot(
    action: Action,
    elements: List[dict],
    allowed_upload_paths: Optional[List[str]],
) -> None:
    """Reject any action the current page did not offer.

    ``allowed_upload_paths=None`` skips the local-filesystem checks on
    uploads — used by trace replay, where the original files need not exist.
    """
    if action.kind in ("scroll", "finish", "request_human"):
        return

    by_ref = {el["ref"]: el for el in elements}
    el = by_ref.get(action.ref)
    if el is None:
        raise InvalidAction(
            f"ref {action.ref!r} is not in the current page snapshot. "
            "Choose a ref from the element list you were shown."
        )
    if el.get("disabled"):
        raise InvalidAction(f"{action.ref} is disabled and cannot be used.")

    tag = el.get("tag", "")
    typ = (el.get("type") or "").lower()

    if action.kind == "fill":
        ok = (
            tag == "textarea"
            or el.get("contenteditable")
            or (tag == "input" and typ in FILLABLE_INPUT_TYPES)
            or el.get("role") in ("combobox", "textbox", "searchbox")
        )
        if not ok:
            raise InvalidAction(
                f"{action.ref} is a {tag}[{typ or el.get('role','')}] and cannot "
                "be filled with text. Use click for buttons/checkboxes, select "
                "for dropdowns, upload for file inputs."
            )
    elif action.kind == "select":
        options = el.get("options") or []
        if tag != "select":
            raise InvalidAction(
                f"{action.ref} is not a <select>. For custom dropdowns, click "
                "the control, then click the desired option in the next snapshot."
            )
        labels = [o.get("text", "") for o in options]
        values = [o.get("value", "") for o in options]
        if action.option not in labels and action.option not in values:
            shown = ", ".join(repr(x) for x in labels[:20])
            raise InvalidAction(
                f"{action.option!r} is not an option of {action.ref}. "
                f"Offered: {shown}."
            )
    elif action.kind == "upload":
        if not (tag == "input" and typ == "file"):
            raise InvalidAction(f"{action.ref} is not a file input.")
        if allowed_upload_paths is None:  # replay mode
            return
        p = str(Path(action.path).expanduser())
        allowed = {str(Path(a).expanduser()) for a in allowed_upload_paths}
        if p not in allowed:
            raise InvalidAction(
                "upload path must be one of the files registered in the "
                f"profile: {sorted(allowed)}."
            )
        if not Path(p).is_file():
            raise InvalidAction(f"upload path {p} does not exist on disk.")
    # click: any known, enabled ref is fine.
