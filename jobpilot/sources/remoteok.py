"""RemoteOK source — free public JSON feed, no API key required.

RemoteOK exposes every active listing at https://remoteok.com/api as a JSON
array. The first element is metadata (a legal notice), the rest are jobs. We
fetch once and filter client-side, which keeps us well within their terms and
avoids hammering the endpoint.
"""
from __future__ import annotations

from collections.abc import Iterable

import requests

from ..models import Job
from .base import JobSource

API_URL = "https://remoteok.com/api"
# RemoteOK returns 403 to the default requests user-agent.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


class RemoteOKSource(JobSource):
    name = "remoteok"
    requires_credentials = False

    def __init__(self, timeout: int = 20) -> None:
        self.timeout = timeout

    def fetch(
        self,
        query: str,
        location: str = "",
        limit: int = 25,
    ) -> Iterable[Job]:
        resp = requests.get(API_URL, headers=HEADERS, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()

        query_terms = [t for t in query.lower().split() if t]
        loc = location.lower().strip()
        found = 0

        for entry in payload:
            # Skip the leading metadata object (has no "id"/"position").
            if not isinstance(entry, dict) or "position" not in entry:
                continue

            job = self._to_job(entry)
            haystack = " ".join(
                [job.title, job.company, job.description, " ".join(job.tags)]
            ).lower()

            if query_terms and not all(t in haystack for t in query_terms):
                continue
            if loc and loc not in job.location.lower() and loc not in haystack:
                continue

            yield job
            found += 1
            if found >= limit:
                break

    @staticmethod
    def _to_job(entry: dict) -> Job:
        salary_min = entry.get("salary_min")
        salary_max = entry.get("salary_max")
        salary = ""
        if salary_min and salary_max:
            salary = f"${salary_min:,} - ${salary_max:,}"

        return Job(
            title=entry.get("position", "").strip(),
            company=entry.get("company", "").strip(),
            location=entry.get("location", "").strip() or "Remote",
            url=entry.get("url", "").strip(),
            source="remoteok",
            description=_strip_html(entry.get("description", "")),
            salary=salary,
            tags=[t for t in entry.get("tags", []) if t],
            posted_at=entry.get("date", ""),
        )


def _strip_html(text: str) -> str:
    """Cheap HTML-to-text so descriptions stay readable in CSV cells."""
    import re

    text = re.sub(r"<[^>]+>", " ", text or "")
    text = re.sub(r"\s+", " ", text)
    return text.strip()
