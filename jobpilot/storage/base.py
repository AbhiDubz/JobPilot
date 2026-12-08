"""Storage interface shared by the file and Supabase backends."""
from __future__ import annotations

from typing import Protocol, Sequence, runtime_checkable

from ..models import Job, SaveResult


@runtime_checkable
class JobRepository(Protocol):
    """Somewhere scraped jobs can be put, idempotently.

    Implementations must be safe to call repeatedly with overlapping batches:
    a job whose ``id`` is already stored counts as ``skipped``, not an error.
    """

    def save_jobs(self, jobs: Sequence[Job]) -> SaveResult:
        ...
