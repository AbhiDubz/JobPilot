"""Serializer contract, against a local fixture — no network.

These pin the properties the agent depends on: closed ref space, stable refs
across snapshots, correct label association, hidden-except-file-inputs.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from jobpilot.agent.serializer import serialize, locator_for

FIXTURE = Path(__file__).parent / "fixtures" / "local_form.html"

pytestmark = pytest.mark.browser


@pytest.fixture(scope="module")
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        pg = browser.new_page()
        pg.goto(FIXTURE.as_uri())
        yield pg
        browser.close()


def test_labels_associate_through_every_mechanism(page):
    snap = serialize(page)
    labels = {e["label"] for e in snap.elements}
    assert "First Name *" in labels          # label[for]
    assert "How did you hear about us?" in labels  # preceding text
    assert "I agree to the terms" in labels  # wrapping label
    assert "Work authorization" in labels    # fieldset legend
    assert "Resume upload" in labels         # aria-label on hidden file input


def test_hidden_elements_skipped_except_file_inputs(page):
    snap = serialize(page)
    types = [(e["tag"], e.get("type")) for e in snap.elements]
    assert ("input", "hidden") not in types   # the token field is invisible
    assert ("input", "file") in types         # display:none file input kept


def test_required_detection_includes_aria(page):
    snap = serialize(page)
    visa = next(e for e in snap.elements if e["label"] == "Work authorization")
    assert visa["required"] is True


def test_select_offers_its_options(page):
    snap = serialize(page)
    country = next(e for e in snap.elements if e["tag"] == "select")
    assert [o["text"] for o in country["options"]] == \
        ["Select...", "United States", "Canada"]


def test_refs_are_stable_across_snapshots(page):
    first = {e["label"]: e["ref"] for e in serialize(page).elements}
    second = {e["label"]: e["ref"] for e in serialize(page).elements}
    assert first == second


def test_ref_resolves_to_the_labeled_element(page):
    snap = serialize(page)
    email = next(e for e in snap.elements if e.get("type") == "email")
    loc = locator_for(page, email["ref"])
    assert loc.get_attribute("name") == "email"


def test_prompt_rendering_is_compact_and_complete(page):
    snap = serialize(page)
    text = snap.to_prompt()
    assert "required" in text and "options=[" in text
    assert "secret" not in text               # hidden token never shown


def test_radio_labels_carry_option_and_question(page):
    page.reload()
    snap = serialize(page)
    radios = [e for e in snap.elements if e.get("type") == "radio"]
    labels = {e["label"] for e in radios}
    assert "Yes — Are you authorized to work in the United States?" in labels
    assert "No — Are you authorized to work in the United States?" in labels
