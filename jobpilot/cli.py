"""Command-line entry point for the JobPilot scraper."""
from __future__ import annotations

import argparse
import sys

from .config import load_dotenv
from .models import Job
from .sources import REGISTRY, get_source
from .storage import save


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
    return p


def _print_table(jobs: list[Job]) -> None:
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


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = _build_parser().parse_args(argv)

    source = get_source(args.source)
    print(
        f"Scraping '{args.query}' from {args.source} "
        f"(limit {args.limit})...",
        file=sys.stderr,
    )
    try:
        jobs = list(source.fetch(args.query, args.location, args.limit))
    except Exception as exc:  # surface a clean message, not a traceback
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    _print_table(jobs)
    summary = save(jobs, args.output, append=not args.overwrite)
    print(
        f"Saved {summary['written']} new job(s) to {summary['path']} "
        f"({summary['skipped']} duplicate(s) skipped).",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
