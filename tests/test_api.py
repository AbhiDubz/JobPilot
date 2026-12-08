"""Endpoint behaviour with a stubbed source — no live scraping in tests."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from jobpilot import api
from jobpilot.models import Job
from jobpilot.sources import REGISTRY
from jobpilot.sources.base import JobSource


class FakeSource(JobSource):
    name = "fake"
    requires_credentials = False
    raises = None

    def fetch(self, query, location="", limit=25):
        if type(self).raises:
            raise type(self).raises
        for i in range(min(limit, 3)):
            yield Job(title=f"{query} {i}", company="Acme",
                      url=f"https://x.test/{i}", source="fake",
                      tags=["python"])


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(REGISTRY, "fake", FakeSource)
    FakeSource.raises = None
    with TestClient(api.app) as c:
        yield c


def test_health_reports_sources_and_store_state(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert "remoteok" in body["sources"]
    assert isinstance(body["supabase"], bool)


def test_search_returns_normalized_jobs_with_ids(client):
    body = client.get("/api/search", params={"query": "python", "source": "fake"}).json()
    assert body["count"] == 3
    assert body["jobs"][0]["id"]                    # fingerprint is exposed
    assert body["jobs"][0]["tags"] == ["python"]    # array, not a joined string


def test_unknown_source_is_a_400_not_a_500(client):
    r = client.get("/api/search", params={"query": "x", "source": "nope"})
    assert r.status_code == 400
    assert "Unknown source" in r.json()["detail"]


def test_empty_query_is_rejected_by_validation(client):
    assert client.get("/api/search", params={"query": ""}).status_code == 422


def test_limit_is_clamped_by_validation(client):
    assert client.get("/api/search", params={"query": "x", "limit": 500}).status_code == 422


def test_upstream_failure_becomes_502(client):
    FakeSource.raises = RuntimeError("board is down")
    r = client.get("/api/search", params={"query": "x", "source": "fake"})
    assert r.status_code == 502
    assert "board is down" in r.json()["detail"]


def test_persistence_failure_does_not_lose_the_results(client, monkeypatch):
    """A broken store must not turn a successful scrape into an error."""
    monkeypatch.setattr(api.Settings, "supabase_enabled", property(lambda self: True))

    class Boom:
        def __init__(self, *a, **k):
            raise RuntimeError("supabase unreachable")

    monkeypatch.setattr(api, "SupabaseJobRepository", Boom)
    body = client.get("/api/search", params={"query": "x", "source": "fake"}).json()
    assert body["count"] == 3
    assert body["persisted"] is None
