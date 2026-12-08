"""Supabase-backed job store.

Dedupe is a database concern here: ``jobs.id`` is the SHA-1 fingerprint and
the primary key, so an overlapping batch resolves as ON CONFLICT DO NOTHING
in one round trip. The response carries only the rows that were actually
inserted, which is where ``written`` and ``skipped`` come from — no read-back,
no per-run rewrite of the whole dataset.
"""
from __future__ import annotations

from typing import Optional, Sequence

from ..config import Settings, get_settings
from ..models import Job, SaveResult

TABLE = "jobs"
# Postgres has a practical ceiling on a single statement's payload; batch so a
# large scrape doesn't become one enormous insert.
BATCH_SIZE = 500


class SupabaseNotConfigured(RuntimeError):
    """Raised when a Supabase operation is attempted with no credentials."""


def make_client(settings: Optional[Settings] = None):
    """Build a service-role Supabase client, or explain why we can't."""
    settings = settings or get_settings()
    if not settings.supabase_enabled:
        raise SupabaseNotConfigured(
            "Supabase is not configured. Set SUPABASE_URL and "
            "SUPABASE_SERVICE_KEY in the environment (or .env)."
        )
    from supabase import create_client  # imported lazily: optional at runtime

    return create_client(settings.supabase_url, settings.supabase_service_key)


class SupabaseJobRepository:
    """Persists jobs to ``public.jobs``."""

    def __init__(self, client=None, settings: Optional[Settings] = None) -> None:
        self.client = client or make_client(settings)

    def save_jobs(self, jobs: Sequence[Job]) -> SaveResult:
        written = 0
        seen_in_batch = set()
        rows = []
        skipped = 0

        # Collapse duplicates inside the batch first: Postgres rejects a
        # single INSERT that hits the same conflict target twice.
        for job in jobs:
            if job.id in seen_in_batch:
                skipped += 1
                continue
            seen_in_batch.add(job.id)
            rows.append(job.to_row())

        for start in range(0, len(rows), BATCH_SIZE):
            chunk = rows[start:start + BATCH_SIZE]
            resp = (
                self.client.table(TABLE)
                .upsert(chunk, on_conflict="id", ignore_duplicates=True)
                .execute()
            )
            inserted = len(resp.data or [])
            written += inserted
            skipped += len(chunk) - inserted

        return SaveResult(written=written, skipped=skipped, target=f"supabase:{TABLE}")

    def recent(self, limit: int = 50) -> list:
        """Most recently discovered postings, newest first."""
        resp = (
            self.client.table(TABLE)
            .select("*")
            .order("first_seen_at", desc=True)
            .limit(limit)
            .execute()
        )
        return resp.data or []
