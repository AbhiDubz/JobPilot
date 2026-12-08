"""Greenhouse/Lever JSON sources against canned payloads — no network."""
from __future__ import annotations

from unittest import mock

from jobpilot.sources.greenhouse import GreenhouseSource
from jobpilot.sources.lever import LeverSource

GH_PAYLOAD = {
    "jobs": [
        {"title": "Backend Engineer", "absolute_url": "https://g.io/1",
         "location": {"name": "Remote"}, "updated_at": "2026-08-01"},
        {"title": "Sales Lead", "absolute_url": "https://g.io/2",
         "location": {"name": "NYC"}, "updated_at": "2026-08-02"},
    ]
}

LEVER_PAYLOAD = [
    {"text": "Platform Engineer", "hostedUrl": "https://l.co/1",
     "categories": {"location": "Remote", "team": "Infra",
                    "commitment": "Full-time"}},
    {"text": "Recruiter", "hostedUrl": "https://l.co/2",
     "categories": {"location": "SF"}},
]


def _resp(payload):
    r = mock.Mock()
    r.status_code = 200
    r.json.return_value = payload
    return r


def test_greenhouse_filters_and_normalizes():
    with mock.patch("jobpilot.sources.greenhouse.requests.get",
                    return_value=_resp(GH_PAYLOAD)), \
         mock.patch("jobpilot.sources.greenhouse.time.sleep"):
        jobs = list(GreenhouseSource(boards=["acme"]).fetch("engineer"))
    assert [j.title for j in jobs] == ["Backend Engineer"]
    assert jobs[0].source == "greenhouse"
    assert jobs[0].company == "acme"


def test_lever_filters_and_normalizes():
    with mock.patch("jobpilot.sources.lever.requests.get",
                    return_value=_resp(LEVER_PAYLOAD)), \
         mock.patch("jobpilot.sources.lever.time.sleep"):
        jobs = list(LeverSource(boards=["acme"]).fetch("engineer",
                                                       location="remote"))
    assert [j.title for j in jobs] == ["Platform Engineer"]
    assert jobs[0].tags == ["Full-time", "Infra"]


def test_limit_stops_early():
    with mock.patch("jobpilot.sources.greenhouse.requests.get",
                    return_value=_resp(GH_PAYLOAD)) as get, \
         mock.patch("jobpilot.sources.greenhouse.time.sleep"):
        jobs = list(GreenhouseSource(boards=["a", "b", "c"]).fetch("", limit=1))
    assert len(jobs) == 1
    assert get.call_count == 1  # never touched boards b, c
