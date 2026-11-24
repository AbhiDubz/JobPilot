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

    @classmethod
    def from_dict(cls, data: dict) -> "Job":
        """Rebuild a Job from :meth:`to_dict` output (or any similar dict).

        Unknown keys (like ``id``) are ignored; ``tags`` may be a list or a
        comma-separated string.
        """
        tags = data.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]

        def text(key: str) -> str:
            value = data.get(key)
            return "" if value is None else str(value).strip()

        job = cls(
            title=text("title"),
            company=text("company"),
            location=text("location"),
            url=text("url"),
            source=text("source"),
            description=text("description"),
            salary=text("salary"),
            tags=[str(t) for t in tags],
            posted_at=text("posted_at"),
        )
        if text("scraped_at"):
            job.scraped_at = text("scraped_at")
        return job

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id
        d["tags"] = ", ".join(self.tags) if self.tags else ""
        return d
