"""Application tracker: saved jobs, their status and notes, in local SQLite.

The database is a single file (``jobpilot.local.db`` in the project root by
default, gitignored via ``*.local.*``). Override with ``JOBPILOT_DB``.
"""
from __future__ import annotations

import csv
import io
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .models import Job

#: Pipeline stages, in display order.
STATUSES = ["saved", "applied", "interviewing", "offer", "rejected"]

DEFAULT_DB = Path(__file__).resolve().parent.parent / "jobpilot.local.db"

_COLUMNS = [
    "id", "title", "company", "location", "url", "source", "description",
    "salary", "tags", "posted_at", "scraped_at",
    "status", "notes", "saved_at", "updated_at",
]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    company     TEXT NOT NULL DEFAULT '',
    location    TEXT NOT NULL DEFAULT '',
    url         TEXT NOT NULL DEFAULT '',
    source      TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    salary      TEXT NOT NULL DEFAULT '',
    tags        TEXT NOT NULL DEFAULT '',
    posted_at   TEXT NOT NULL DEFAULT '',
    scraped_at  TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'saved',
    notes       TEXT NOT NULL DEFAULT '',
    saved_at    TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Tracker:
    """Tiny persistence layer. Opens a fresh connection per call, so it's
    safe to share one instance across Flask's request threads."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else DEFAULT_DB
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open, commit on success (roll back on error), and always close."""
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # -- reads -------------------------------------------------------------
    def list(self, status: str | None = None) -> list[dict]:
        sql = "SELECT * FROM jobs"
        args: tuple = ()
        if status:
            sql += " WHERE status = ?"
            args = (status,)
        sql += " ORDER BY updated_at DESC"
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(sql, args)]

    def get(self, job_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

    def statuses_for(self, ids: list[str]) -> dict[str, str]:
        """Map job id -> status for whichever of ``ids`` are tracked."""
        if not ids:
            return {}
        marks = ",".join("?" for _ in ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT id, status FROM jobs WHERE id IN ({marks})", ids
            ).fetchall()
        return {r["id"]: r["status"] for r in rows}

    def counts(self) -> dict[str, int]:
        out = {s: 0 for s in STATUSES}
        with self._connect() as conn:
            for row in conn.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status"):
                out[row["status"]] = row["n"]
        out["all"] = sum(out[s] for s in STATUSES)
        return out

    # -- writes ------------------------------------------------------------
    def save(self, job: Job, status: str = "saved") -> dict:
        """Add a job. If it's already tracked, keep its status and notes."""
        if not job.title:
            raise ValueError("A job needs at least a title.")
        _check_status(status)
        existing = self.get(job.id)
        if existing:
            return existing
        now = _now()
        row = job.to_dict()
        row.update(status=status, notes="", saved_at=now, updated_at=now)
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO jobs ({', '.join(_COLUMNS)}) "
                f"VALUES ({', '.join('?' for _ in _COLUMNS)})",
                [row.get(c, "") or "" for c in _COLUMNS],
            )
        return self.get(job.id)  # type: ignore[return-value]

    def update(self, job_id: str, *, status: str | None = None,
               notes: str | None = None) -> dict | None:
        sets, args = [], []
        if status is not None:
            _check_status(status)
            sets.append("status = ?")
            args.append(status)
        if notes is not None:
            sets.append("notes = ?")
            args.append(notes)
        if not sets:
            return self.get(job_id)
        sets.append("updated_at = ?")
        args.extend([_now(), job_id])
        with self._connect() as conn:
            cur = conn.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE id = ?", args)
        return self.get(job_id) if cur.rowcount else None

    def delete(self, job_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        return cur.rowcount > 0

    # -- export ------------------------------------------------------------
    def to_csv(self, status: str | None = None) -> str:
        buf = io.StringIO()
        cols = ["status", "title", "company", "location", "salary", "url",
                "source", "posted_at", "saved_at", "updated_at", "notes", "tags"]
        writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(self.list(status))
        return buf.getvalue()


def _check_status(status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"Unknown status {status!r}. Use one of: {', '.join(STATUSES)}")
