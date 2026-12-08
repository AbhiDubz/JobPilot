"""Greenhouse postings via the public JSON API — the reading side.

``boards-api.greenhouse.io/v1/boards/{slug}/jobs`` is public and needs no
key. The *application* is genuinely UI-driven (see jobpilot.ats.greenhouse);
this source exists because reading postings through the JSON API is politer
and more reliable than scraping the same data out of HTML.

Boards to read come from the JOBPILOT_GH_BOARDS env var (comma-separated
slugs) or the constructor.
"""
from __future__ import annotations

import os
import time
from collections.abc import Iterable
from typing import List, Optional

import requests

from ..models import Job
from .base import JobSource

API = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
DEFAULT_BOARDS = ["gitlab", "datadog", "cloudflare", "figma", "discord"]


class GreenhouseSource(JobSource):
    name = "greenhouse"
    requires_credentials = False

    def __init__(self, boards: Optional[List[str]] = None,
                 timeout: int = 20) -> None:
        env = os.environ.get("JOBPILOT_GH_BOARDS", "")
        self.boards = boards or \
            [b.strip() for b in env.split(",") if b.strip()] or DEFAULT_BOARDS
        self.timeout = timeout

    def fetch(self, query: str, location: str = "",
              limit: int = 25) -> Iterable[Job]:
        terms = [t for t in query.lower().split() if t]
        loc = location.lower().strip()
        found = 0
        for slug in self.boards:
            resp = requests.get(API.format(slug=slug), timeout=self.timeout)
            if resp.status_code != 200:
                continue
            for item in resp.json().get("jobs", []):
                title = item.get("title", "")
                job_loc = (item.get("location") or {}).get("name", "")
                hay = f"{title} {job_loc}".lower()
                if terms and not all(t in hay for t in terms):
                    continue
                if loc and loc not in job_loc.lower():
                    continue
                yield Job(
                    title=title,
                    company=slug,
                    location=job_loc,
                    url=item.get("absolute_url", ""),
                    source="greenhouse",
                    posted_at=item.get("updated_at", ""),
                )
                found += 1
                if found >= limit:
                    return
            time.sleep(1.0)  # one request per second beats a ban
