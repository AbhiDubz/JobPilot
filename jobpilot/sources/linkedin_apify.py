"""LinkedIn source via Apify (optional).

LinkedIn blocks direct scraping, so this delegates to the Apify actor
``crawlworks/linkedin-jobs-scraper``. It only runs if an API token is present
in ``APIFY_API_TOKEN`` (environment variable or the project's ``.env`` file).
Never hardcode the token.

    pip install apify-client
    echo 'APIFY_API_TOKEN=apify_api_xxx' >> .env
"""
from __future__ import annotations

import importlib.util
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

    def setup_problem(self) -> str:
        if not self.token:
            return "Add APIFY_API_TOKEN to a .env file in the project folder."
        if importlib.util.find_spec("apify_client") is None:
            return "Install apify-client: pip install apify-client"
        return ""

    def fetch(
        self,
        query: str,
        location: str = "",
        limit: int = 25,
    ) -> Iterable[Job]:
        problem = self.setup_problem()
        if problem:
            raise RuntimeError(f"LinkedIn isn't set up yet. {problem}")
        from apify_client import ApifyClient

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
