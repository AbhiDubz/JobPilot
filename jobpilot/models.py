"""Shared data model for a scraped job posting."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone


@dataclass
class Job:
    """A single job posting, normalized across all sources."""

    title: str
    company: str
    location: str = ""
    url: str = ""
    source: str = ""
    description: str = ""
    salary: str = ""
    tags: list[str] = field(default_factory=list)
    posted_at: str = ""  # ISO-8601 string when available
    scraped_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @property
    def id(self) -> str:
        """Stable fingerprint used for deduplication.

        Prefers the posting URL; falls back to title+company+location so the
        same job from different runs collapses to one row.
        """
        basis = self.url.strip().lower() or "|".join(
            (self.title.strip().lower(), self.company.strip().lower(),
             self.location.strip().lower())
        )
        return hashlib.sha1(basis.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id
        d["tags"] = ", ".join(self.tags) if self.tags else ""
        return d
