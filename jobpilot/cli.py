"""Command-line entry point for the JobPilot scraper."""
from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from .config import get_settings
from .models import Job
from .sources import REGISTRY, get_source
from .storage import (
    FileJobRepository,
    SupabaseJobRepository,
    SupabaseNotConfigured,
)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="jobpilot",
        description="Scrape job postings from one or more job boards.",
    )
    p.add_argument("query", help='Search terms, e.g. "python developer"')
    p.add_argument(
        "-l", "--location", default="",
        help="Location filter, e.g. 'Remote' or 'Washington'",
    )
    p.add_argument(
        "-s", "--source", default="remoteok", choices=sorted(REGISTRY),
        help="Job board to scrape (default: remoteok)",
    )
    p.add_argument(
        "-n", "--limit", type=int, default=25,
        help="Max postings to fetch (default: 25)",
    )
    p.add_argument(
        "-o", "--output", default="jobs.csv",
        help="Output file, .csv or .json (default: jobs.csv)",
    )
    p.add_argument(
        "--overwrite", action="store_true",
        help="Replace the output file instead of appending + deduping",
    )
    p.add_argument(
        "--supabase", action="store_true",
        help="Store in Supabase instead of a file (needs SUPABASE_URL "
             "and SUPABASE_SERVICE_KEY)",
    )
    return p


def _print_table(jobs: Sequence[Job]) -> None:
    if not jobs:
        print("No matching jobs found.")
        return
    for i, job in enumerate(jobs, 1):
        salary = f"  |  {job.salary}" if job.salary else ""
        print(f"{i:>3}. {job.title}  @  {job.company}")
        print(f"     {job.location}{salary}")
        if job.url:
            print(f"     {job.url}")
    print()


def main(argv: Optional[list] = None) -> int:
    args = _build_parser().parse_args(argv)

    source = get_source(args.source)
    print(
        f"Scraping '{args.query}' from {args.source} (limit {args.limit})...",
        file=sys.stderr,
    )
    try:
        jobs = list(source.fetch(args.query, args.location, args.limit))
    except Exception as exc:  # surface a clean message, not a traceback
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    _print_table(jobs)

    try:
        if args.supabase:
            repo = SupabaseJobRepository(settings=get_settings())
        else:
            repo = FileJobRepository(args.output, append=not args.overwrite)
        summary = repo.save_jobs(jobs)
    except SupabaseNotConfigured as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error saving results: {exc}", file=sys.stderr)
        return 1

    print(
        f"Saved {summary.written} new job(s) to {summary.target} "
        f"({summary.skipped} duplicate(s) skipped).",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
