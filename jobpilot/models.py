"""Shared data models.

``Job`` is the normalized shape every source produces and every storage
backend consumes. It is a Pydantic model so the same definition validates
scraper output, serializes to the API, and maps onto the ``jobs`` table.

Python 3.9 note: PEP 585 generics (``list[str]``) are fine, PEP 604 unions
(``str | None``) are not — use ``Optional``.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, computed_field


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Job(BaseModel):
    """A single job posting, normalized across all sources."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str
    company: str
    location: str = ""
    url: str = ""
    source: str = ""
    description: str = ""
    salary: str = ""
    tags: list[str] = Field(default_factory=list)
    posted_at: str = ""  # ISO-8601 string when the source provides one
    scraped_at: str = Field(default_factory=_utcnow_iso)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def id(self) -> str:
        """Stable fingerprint used for deduplication.

        Prefers the posting URL; falls back to title+company+location so the
        same job seen in different runs collapses to one row. This value is
        the primary key of ``public.jobs``, which is what turns cross-run
        dedupe into a single ``ON CONFLICT DO NOTHING``.
        """
        basis = self.url.strip().lower() or "|".join(
            (self.title.strip().lower(), self.company.strip().lower(),
             self.location.strip().lower())
        )
        return hashlib.sha1(basis.encode("utf-8")).hexdigest()

    def to_row(self) -> dict:
        """Row shape for the ``jobs`` table (``tags`` stays a real array)."""
        return self.model_dump()

    def to_csv_row(self) -> dict:
        """Flattened shape for CSV cells, where arrays don't survive."""
        row = self.model_dump()
        row["tags"] = ", ".join(self.tags)
        return row


class SaveResult(BaseModel):
    """What a storage backend did with a batch of jobs."""

    written: int = 0
    skipped: int = 0
    target: str = ""
