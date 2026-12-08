"""Lever postings via the public JSON API (no key).

``api.lever.co/v0/postings/{slug}?mode=json``. Same shape of politeness as
the Greenhouse source; slugs from JOBPILOT_LEVER_BOARDS or the constructor.
"""
from __future__ import annotations

import os
import time
from collections.abc import Iterable
from typing import List, Optional

import requests

from ..models import Job
from .base import JobSource

API = "https://api.lever.co/v0/postings/{slug}?mode=json"
DEFAULT_BOARDS = ["voleon", "kraken", "veeva"]


class LeverSource(JobSource):
    name = "lever"
    requires_credentials = False

    def __init__(self, boards: Optional[List[str]] = None,
                 timeout: int = 20) -> None:
        env = os.environ.get("JOBPILOT_LEVER_BOARDS", "")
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
            for item in resp.json():
                title = item.get("text", "")
                cats = item.get("categories") or {}
                job_loc = cats.get("location") or ""
                hay = f"{title} {job_loc} {cats.get('team','')}".lower()
                if terms and not all(t in hay for t in terms):
                    continue
                if loc and loc not in job_loc.lower():
                    continue
                yield Job(
                    title=title,
                    company=slug,
                    location=job_loc,
                    url=item.get("hostedUrl", ""),
                    source="lever",
                    tags=[t for t in (cats.get("commitment"),
                                      cats.get("team")) if t],
                )
                found += 1
                if found >= limit:
                    return
            time.sleep(1.0)
