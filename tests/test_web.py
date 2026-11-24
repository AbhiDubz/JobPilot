"""API tests for the dashboard. Run with:  python -m pytest -q"""
from __future__ import annotations

import pytest

from jobpilot import web
from jobpilot.models import Job
from jobpilot.sources import REGISTRY
from jobpilot.sources.base import JobSource


class FakeSource(JobSource):
    name = "fake"

    def fetch(self, query, location="", limit=25):
        for i in range(min(limit, 3)):
            yield Job(
                title=f"{query} engineer {i}", company=f"Co {i}",
                location="Remote", url=f"https://example.com/{i}",
                source="fake", description="Line one\n\nLine two",
                tags=["python", "remote"],
            )


class BrokenSource(JobSource):
    name = "broken"

    def fetch(self, query, location="", limit=25):
        raise RuntimeError("board is down")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setitem(REGISTRY, "fake", FakeSource)
    monkeypatch.setitem(REGISTRY, "broken", BrokenSource)
    app = web.create_app(str(tmp_path / "test.db"))
    return app.test_client()


def test_index_renders(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"JobPilot" in res.data


def test_sources_report_setup_state(client, monkeypatch):
    monkeypatch.delenv("APIFY_API_TOKEN", raising=False)
    data = client.get("/api/sources").get_json()["sources"]
    by_name = {s["name"]: s for s in data}
    assert by_name["remoteok"]["ready"] is True
    assert by_name["linkedin"]["ready"] is False
    assert "APIFY_API_TOKEN" in by_name["linkedin"]["problem"]


def test_search_validation(client):
    assert client.get("/api/search?query=").status_code == 400
    assert client.get("/api/search?query=x&source=nope").status_code == 400


def test_search_errors_are_clean(client):
    res = client.get("/api/search?query=x&source=broken")
    assert res.status_code == 502
    assert res.get_json()["error"] == "board is down"


def test_full_tracker_flow(client):
    jobs = client.get("/api/search?query=python&source=fake&limit=2").get_json()["jobs"]
    assert len(jobs) == 2 and all(j["status"] == "" for j in jobs)

    # save one
    res = client.post("/api/jobs", json=jobs[0])
    assert res.status_code == 201
    saved = res.get_json()["job"]
    assert saved["status"] == "saved" and saved["id"] == jobs[0]["id"]
    assert res.get_json()["counts"]["all"] == 1

    # saving again is idempotent
    client.post("/api/jobs", json=jobs[0])
    assert client.get("/api/jobs").get_json()["counts"]["all"] == 1

    # search now marks it as tracked
    again = client.get("/api/search?query=python&source=fake&limit=2").get_json()["jobs"]
    assert again[0]["status"] == "saved" and again[1]["status"] == ""

    # move through the pipeline + notes
    res = client.patch(f"/api/jobs/{saved['id']}", json={"status": "applied", "notes": "Referral from Sam"})
    body = res.get_json()
    assert body["job"]["status"] == "applied" and body["job"]["notes"] == "Referral from Sam"
    assert body["counts"]["applied"] == 1 and body["counts"]["saved"] == 0

    assert client.patch(f"/api/jobs/{saved['id']}", json={"status": "bogus"}).status_code == 400
    assert client.patch("/api/jobs/missing", json={"status": "applied"}).status_code == 404

    # filter + export
    assert len(client.get("/api/jobs?status=applied").get_json()["jobs"]) == 1
    assert client.get("/api/jobs?status=offer").get_json()["jobs"] == []
    csv_text = client.get("/api/jobs/export.csv").get_data(as_text=True)
    assert "Referral from Sam" in csv_text and csv_text.startswith("status,title")

    # remove
    assert client.delete(f"/api/jobs/{saved['id']}").status_code == 200
    assert client.delete(f"/api/jobs/{saved['id']}").status_code == 404
    assert client.get("/api/jobs").get_json()["counts"]["all"] == 0


def test_save_requires_title(client):
    assert client.post("/api/jobs", json={"company": "x"}).status_code == 400


def test_job_roundtrip_keeps_id():
    job = Job(title="A", company="B", url="https://x.y/1", tags=["a", "b"])
    again = Job.from_dict(job.to_dict())
    assert again.id == job.id and again.tags == ["a", "b"]


def test_remoteok_cleans_descriptions():
    from jobpilot.sources.remoteok import _fix_mojibake, _strip_html
    assert _fix_mojibake("Itâ\x80\x99s") == "It’s"
    assert _fix_mojibake("Café, naïve") == "Café, naïve"  # real Latin-1 text untouched
    text = _strip_html("<p>Itâ\x80\x99s great</p><ul><li>Python</li><li>SQL &amp; dbt</li></ul>")
    assert text == "It’s great\n\n• Python\n• SQL & dbt"
