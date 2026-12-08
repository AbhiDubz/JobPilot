"""Both validation layers: wire parsing and snapshot validation."""
from __future__ import annotations

import pytest

from jobpilot.agent.actions import (
    InvalidAction, WireAction, parse_wire, validate_against_snapshot,
)

ELEMENTS = [
    {"ref": "e1", "tag": "input", "type": "text", "label": "First Name"},
    {"ref": "e2", "tag": "select", "type": None, "label": "Country",
     "options": [{"value": "us", "text": "United States"},
                 {"value": "ca", "text": "Canada"}]},
    {"ref": "e3", "tag": "button", "type": "submit", "label": "Submit"},
    {"ref": "e4", "tag": "input", "type": "file", "label": "Resume"},
    {"ref": "e5", "tag": "input", "type": "text", "label": "Disabled",
     "disabled": True},
]


def _validate(action):
    validate_against_snapshot(action, ELEMENTS, ["/tmp/resume.pdf"])


def test_wire_missing_fields_rejected():
    with pytest.raises(InvalidAction):
        parse_wire(WireAction(op="fill", ref="e1"))          # no value
    with pytest.raises(InvalidAction):
        parse_wire(WireAction(op="select", ref="e2"))        # no option
    with pytest.raises(InvalidAction):
        parse_wire(WireAction(op="request_human"))           # no reason


def test_hallucinated_ref_rejected():
    with pytest.raises(InvalidAction, match="not in the current page"):
        _validate(parse_wire(WireAction(op="fill", ref="e99", value="x")))


def test_fill_on_a_button_rejected():
    with pytest.raises(InvalidAction, match="cannot"):
        _validate(parse_wire(WireAction(op="fill", ref="e3", value="x")))


def test_select_option_must_be_offered():
    ok = parse_wire(WireAction(op="select", ref="e2", option="Canada"))
    _validate(ok)  # by label
    _validate(parse_wire(WireAction(op="select", ref="e2", option="us")))  # by value
    with pytest.raises(InvalidAction, match="not an option"):
        _validate(parse_wire(WireAction(op="select", ref="e2", option="France")))


def test_upload_only_profile_registered_files(tmp_path):
    real = tmp_path / "resume.pdf"
    real.write_bytes(b"%PDF-1.4")
    action = parse_wire(WireAction(op="upload", ref="e4", path=str(real)))
    validate_against_snapshot(action, ELEMENTS, [str(real)])  # registered: ok
    with pytest.raises(InvalidAction, match="registered in the"):
        validate_against_snapshot(action, ELEMENTS, ["/other/file.pdf"])


def test_disabled_elements_untouchable():
    with pytest.raises(InvalidAction, match="disabled"):
        _validate(parse_wire(WireAction(op="fill", ref="e5", value="x")))
