"""RemoteOK source — free public JSON feed, no API key required.

RemoteOK exposes every active listing at https://remoteok.com/api as a JSON
array. The first element is metadata (a legal notice), the rest are jobs. We
fetch once and filter client-side, which keeps us well within their terms and
avoids hammering the endpoint.
"""
from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterable

import requests

from ..models import Job
from .base import JobSource

API_URL = "https://remoteok.com/api"
CACHE_SECONDS = 10 * 60
_cache: tuple[float, list] | None = None
_cache_lock = threading.Lock()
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

    def _feed(self) -> list:
        """The whole feed, fetched at most once per CACHE_SECONDS.

        Every search filters the same feed, so the dashboard can search as
        often as you like without re-downloading ~1 MB each time.
        """
        global _cache
        now = time.monotonic()
        with _cache_lock:
            if _cache and now - _cache[0] < CACHE_SECONDS:
                return _cache[1]
            try:
                resp = requests.get(API_URL, headers=HEADERS, timeout=self.timeout)
                resp.raise_for_status()
                payload = resp.json()
            except requests.RequestException as exc:
                if _cache:  # stale results beat an error page
                    return _cache[1]
                raise RuntimeError(f"Couldn't reach RemoteOK ({exc}).") from exc
            _cache = (now, payload)
            return payload

    def fetch(
        self,
        query: str,
        location: str = "",
        limit: int = 25,
    ) -> Iterable[Job]:
        payload = self._feed()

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
        salary_min = _as_int(entry.get("salary_min"))
        salary_max = _as_int(entry.get("salary_max"))
        salary = ""
        if salary_min and salary_max and salary_min != salary_max:
            salary = f"${salary_min:,} - ${salary_max:,}"
        elif salary_min or salary_max:
            salary = f"${(salary_min or salary_max):,}"

        return Job(
            title=_fix_mojibake(entry.get("position") or "").strip(),
            company=_fix_mojibake(entry.get("company") or "").strip(),
            location=_fix_mojibake(entry.get("location") or "").strip() or "Remote",
            url=(entry.get("url") or "").strip(),
            source="remoteok",
            description=_strip_html(entry.get("description", "")),
            salary=salary,
            tags=[t for t in entry.get("tags", []) if t],
            posted_at=entry.get("date", ""),
        )


def _as_int(value) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


_MOJIBAKE = re.compile(r"[\u00c2-\u00f4][\u0080-\u00bf]{1,3}")


def _fix_mojibake(text: str) -> str:
    """Repair UTF-8 that was decoded as Latin-1 (RemoteOK's feed does this:
    "It\u00e2\u0080\u0099s" instead of "It's")."""
    if not _MOJIBAKE.search(text):
        return text
    try:
        return text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        def one(m: re.Match) -> str:
            try:
                return m.group(0).encode("latin-1").decode("utf-8")
            except UnicodeDecodeError:
                return m.group(0)
        return _MOJIBAKE.sub(one, text)


def _strip_html(text: str) -> str:
    """HTML-to-text that keeps paragraph breaks so descriptions stay readable."""
    import html

    text = _fix_mojibake(text or "")
    text = re.sub(r"(?i)<\s*br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</\s*(p|div|h[1-6]|ul|ol)\s*>", "\n\n", text)
    text = re.sub(r"(?i)<\s*li[^>]*>", "\n• ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
