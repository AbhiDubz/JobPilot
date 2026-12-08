"""The fingerprint is the primary key of public.jobs — pin its behaviour."""
from __future__ import annotations

from jobpilot.models import Job


def test_url_drives_identity_case_and_space_insensitively():
    a = Job(title="Engineer", company="Acme", url="https://x.test/1")
    b = Job(title="Totally Different", company="Other", url="HTTPS://X.TEST/1 ")
    assert a.id == b.id


def test_falls_back_to_title_company_location_without_url():
    a = Job(title="Engineer", company="Acme", location="Remote")
    b = Job(title="engineer", company="ACME", location="remote")
    assert a.id == b.id


def test_different_jobs_get_different_ids():
    a = Job(title="Engineer", company="Acme")
    b = Job(title="Engineer", company="Globex")
    assert a.id != b.id


def test_id_is_serialized_so_storage_backends_see_it():
    job = Job(title="Engineer", company="Acme", tags=["python", "api"])
    row = job.to_row()
    assert row["id"] == job.id
    assert row["tags"] == ["python", "api"]      # real array for Postgres
    assert job.to_csv_row()["tags"] == "python, api"  # flattened for CSV
