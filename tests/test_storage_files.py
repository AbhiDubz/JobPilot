"""File backend keeps working with no credentials at all."""
from __future__ import annotations

import csv
import json

from jobpilot.models import Job
from jobpilot.storage import FileJobRepository


def _job(n: int) -> Job:
    return Job(title=f"Role {n}", company="Acme", url=f"https://x.test/{n}")


def test_append_skips_ids_already_on_disk(tmp_path):
    out = tmp_path / "jobs.csv"
    first = FileJobRepository(out).save_jobs([_job(1), _job(2)])
    assert (first.written, first.skipped) == (2, 0)

    second = FileJobRepository(out).save_jobs([_job(2), _job(3)])
    assert (second.written, second.skipped) == (1, 1)

    with out.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 3


def test_duplicates_within_one_batch_collapse(tmp_path):
    out = tmp_path / "jobs.csv"
    result = FileJobRepository(out).save_jobs([_job(1), _job(1), _job(1)])
    assert (result.written, result.skipped) == (1, 2)


def test_overwrite_discards_previous_contents(tmp_path):
    out = tmp_path / "jobs.json"
    FileJobRepository(out).save_jobs([_job(1), _job(2)])
    result = FileJobRepository(out, append=False).save_jobs([_job(9)])

    assert (result.written, result.skipped) == (1, 0)
    assert [r["title"] for r in json.loads(out.read_text())] == ["Role 9"]


def test_corrupt_destination_does_not_crash_the_run(tmp_path):
    out = tmp_path / "jobs.json"
    out.write_text("{ not json at all")
    result = FileJobRepository(out).save_jobs([_job(1)])
    assert result.written == 1
