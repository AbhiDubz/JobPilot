"""CSV / JSON persistence.

Kept from the pre-Supabase build so the CLI still works with no credentials
at all. It reads the destination to learn which ids exist, which is O(n) per
run — fine for a local scratch file, and the reason the service uses Postgres
instead.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Sequence, Union

from ..models import Job, SaveResult

FIELDNAMES = [
    "id", "title", "company", "location", "salary", "tags",
    "url", "source", "posted_at", "scraped_at", "description",
]


def _load_existing_ids(path: Path) -> set:
    """Return ids already stored so repeat runs stay deduplicated."""
    if not path.exists():
        return set()
    try:
        if path.suffix == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            return {row.get("id", "") for row in data if row.get("id")}
        with path.open("r", newline="", encoding="utf-8") as fh:
            return {row["id"] for row in csv.DictReader(fh) if row.get("id")}
    except (json.JSONDecodeError, KeyError, OSError):
        return set()


class FileJobRepository:
    """Writes jobs to a ``.csv`` or ``.json`` file."""

    def __init__(self, path: Union[str, Path], append: bool = True) -> None:
        self.path = Path(path)
        self.append = append

    def save_jobs(self, jobs: Sequence[Job]) -> SaveResult:
        out = self.path
        out.parent.mkdir(parents=True, exist_ok=True)

        seen = _load_existing_ids(out) if self.append else set()
        fresh = []
        skipped = 0
        for job in jobs:
            if job.id in seen:
                skipped += 1
                continue
            seen.add(job.id)
            fresh.append(job.to_csv_row())

        if out.suffix == ".json":
            self._save_json(out, fresh)
        else:
            self._save_csv(out, fresh)

        return SaveResult(written=len(fresh), skipped=skipped, target=str(out))

    def _save_csv(self, out: Path, rows: list) -> None:
        exists = out.exists() and self.append
        with out.open("a" if exists else "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=FIELDNAMES, extrasaction="ignore")
            if not exists:
                writer.writeheader()
            writer.writerows(rows)

    def _save_json(self, out: Path, rows: list) -> None:
        existing = []
        if self.append and out.exists():
            try:
                existing = json.loads(out.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                existing = []
        out.write_text(
            json.dumps(existing + rows, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


def save(
    jobs: Sequence[Job],
    path: Union[str, Path],
    append: bool = True,
) -> SaveResult:
    """Convenience wrapper kept for library users and the CLI."""
    return FileJobRepository(path, append=append).save_jobs(jobs)
