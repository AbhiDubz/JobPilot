"""Adapter detection and submit recognition — the dry-run gate's inputs."""
from __future__ import annotations

from jobpilot.ats import detect_adapter
from jobpilot.ats.greenhouse import GreenhouseAdapter
from jobpilot.ats.lever import LeverAdapter


def test_detection_by_host():
    assert isinstance(detect_adapter(
        "https://job-boards.greenhouse.io/gitlab/jobs/1"), GreenhouseAdapter)
    assert isinstance(detect_adapter(
        "https://boards.greenhouse.io/stripe/jobs/2"), GreenhouseAdapter)
    assert isinstance(detect_adapter(
        "https://jobs.lever.co/plaid/uuid-here"), LeverAdapter)
    assert detect_adapter("https://example.com/careers/1") is None


def test_greenhouse_submit_recognition():
    gh = GreenhouseAdapter()
    assert gh.is_submit({"tag": "button", "label": "Submit application"})
    assert gh.is_submit({"tag": "button", "label": "Submit"})
    assert not gh.is_submit({"tag": "button", "label": "Apply now"})
    assert not gh.is_submit({"tag": "a", "label": "Submit application"})
    assert not gh.is_submit({"tag": "button", "label": "Attach resume"})


def test_lever_submit_recognition():
    lever = LeverAdapter()
    assert lever.is_submit({"tag": "button", "label": "Submit application"})
    assert not lever.is_submit({"tag": "button", "label": "Next"})
