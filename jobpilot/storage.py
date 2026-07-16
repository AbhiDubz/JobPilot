"""Persist scraped jobs to CSV / JSON with cross-run deduplication."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .models import Job

FIELDNAMES = [
    "id", "title", "company", "location", "salary", "tags",
    "url", "source", "posted_at", "scraped_at", "description",
]


def _load_existing_ids(path: Path) -> set[str]:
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


def save(jobs: list[Job], path: str | Path, append: bool = True) -> dict:
    """Write ``jobs`` to ``path`` (.csv or .json), skipping duplicates.

    Returns a summary dict: ``{"written": N, "skipped": M, "path": ...}``.
    """
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)

    seen = _load_existing_ids(out) if append else set()
    fresh: list[dict] = []
    skipped = 0
    for job in jobs:
        if job.id in seen:
            skipped += 1
            continue
        seen.add(job.id)
        fresh.append(job.to_dict())

    if out.suffix == ".json":
        _save_json(out, fresh, append)
    else:
        _save_csv(out, fresh, append)

    return {"written": len(fresh), "skipped": skipped, "path": str(out)}


def _save_csv(out: Path, rows: list[dict], append: bool) -> None:
    exists = out.exists() and append
    mode = "a" if exists else "w"
    with out.open(mode, newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDNAMES, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        writer.writerows(rows)


def _save_json(out: Path, rows: list[dict], append: bool) -> None:
    existing: list[dict] = []
    if append and out.exists():
        try:
            existing = json.loads(out.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            existing = []
    out.write_text(
        json.dumps(existing + rows, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
