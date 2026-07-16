"""LinkedIn source via Apify (optional).

LinkedIn blocks direct scraping, so this delegates to the Apify actor
``crawlworks/linkedin-jobs-scraper``. It only runs if an API token is present
in the ``APIFY_API_TOKEN`` environment variable — never hardcode the token.

    pip install apify-client
    export APIFY_API_TOKEN=apify_api_xxx   # PowerShell: $env:APIFY_API_TOKEN="..."
"""
from __future__ import annotations

import os
from collections.abc import Iterable

from ..models import Job
from .base import JobSource

ACTOR_ID = "crawlworks/linkedin-jobs-scraper"


class LinkedInApifySource(JobSource):
    name = "linkedin"
    requires_credentials = True

    def __init__(self, token: str | None = None) -> None:
        self.token = token or os.environ.get("APIFY_API_TOKEN", "")

    def fetch(
        self,
        query: str,
        location: str = "",
        limit: int = 25,
    ) -> Iterable[Job]:
        if not self.token:
            raise RuntimeError(
                "LinkedIn source needs an Apify token. Set the "
                "APIFY_API_TOKEN environment variable."
            )
        try:
            from apify_client import ApifyClient
        except ImportError as exc:  # pragma: no cover - optional dep
            raise RuntimeError(
                "The 'linkedin' source requires apify-client. "
                "Install it with: pip install apify-client"
            ) from exc

        client = ApifyClient(self.token)
        run = client.actor(ACTOR_ID).call(
            run_input={
                "query": query,
                "location": location,
                "jobsToFetch": limit,
            }
        )
        if run is None:
            return

        for item in client.dataset(run["defaultDatasetId"]).iterate_items():
            yield Job(
                title=item.get("title", "") or item.get("position", ""),
                company=item.get("companyName", "") or item.get("company", ""),
                location=item.get("location", ""),
                url=item.get("jobUrl", "") or item.get("url", ""),
                source="linkedin",
                description=item.get("description", ""),
                salary=item.get("salary", "") or "",
                posted_at=item.get("postedAt", "") or item.get("postedDate", ""),
            )
