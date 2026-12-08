"""Supabase repo accounting, against a fake client (no network).

The point under test is that `written`/`skipped` are derived from what the
database actually inserted, not from a client-side guess.
"""
from __future__ import annotations

import pytest

from jobpilot.models import Job
from jobpilot.storage import SupabaseJobRepository, SupabaseNotConfigured
from jobpilot.storage.supabase_repo import make_client
from jobpilot.config import Settings


class _Response:
    def __init__(self, data):
        self.data = data


class _FakeTable:
    """Mimics ON CONFLICT DO NOTHING: returns only newly inserted rows."""

    def __init__(self, store):
        self.store = store
        self._pending = []

    def upsert(self, rows, on_conflict="id", ignore_duplicates=False):
        self._pending = rows
        return self

    def execute(self):
        inserted = []
        for row in self._pending:
            if row["id"] not in self.store:
                self.store[row["id"]] = row
                inserted.append(row)
        return _Response(inserted)


class _FakeClient:
    def __init__(self):
        self.store = {}

    def table(self, name):
        return _FakeTable(self.store)


def _job(n: int) -> Job:
    return Job(title=f"Role {n}", company="Acme", url=f"https://x.test/{n}")


def test_counts_come_from_rows_the_database_accepted():
    repo = SupabaseJobRepository(client=_FakeClient())
    first = repo.save_jobs([_job(1), _job(2)])
    assert (first.written, first.skipped) == (2, 0)

    second = repo.save_jobs([_job(2), _job(3)])
    assert (second.written, second.skipped) == (1, 1)
    assert second.target == "supabase:jobs"


def test_intra_batch_duplicates_collapse_before_insert():
    """Postgres rejects one INSERT hitting the same conflict target twice."""
    client = _FakeClient()
    repo = SupabaseJobRepository(client=client)
    result = repo.save_jobs([_job(1), _job(1), _job(2)])

    assert (result.written, result.skipped) == (2, 1)
    assert len(client.store) == 2


def test_missing_credentials_fail_loudly_not_silently():
    with pytest.raises(SupabaseNotConfigured):
        make_client(Settings(supabase_url="", supabase_service_key=""))
