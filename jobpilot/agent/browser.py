"""Playwright session management and per-domain politeness.

One persistent Chromium context per profile directory, so a login survives
across steps and across runs. A per-domain rate limiter sits in front of
navigation: one navigation per domain per POLITE_DELAY seconds, because one
request per second beats a ban.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

POLITE_DELAY_S = 1.0
DEFAULT_STATE_DIR = Path(".jobpilot/browser")


class _DomainThrottle:
    def __init__(self, delay_s: float = POLITE_DELAY_S) -> None:
        self.delay_s = delay_s
        self._last: dict = {}

    def wait(self, url: str) -> None:
        domain = urlparse(url).netloc
        last = self._last.get(domain, 0.0)
        gap = self.delay_s - (time.monotonic() - last)
        if gap > 0:
            time.sleep(gap)
        self._last[domain] = time.monotonic()


class BrowserSession:
    """Owns the Playwright lifecycle. Use as a context manager."""

    def __init__(
        self,
        headless: bool = True,
        state_dir: Optional[Path] = None,
        slow_mo_ms: int = 0,
    ) -> None:
        self.headless = headless
        self.state_dir = Path(state_dir or DEFAULT_STATE_DIR)
        self.slow_mo_ms = slow_mo_ms
        self.throttle = _DomainThrottle()
        self._pw = None
        self._context = None
        self.page = None

    def __enter__(self) -> "BrowserSession":
        from playwright.sync_api import sync_playwright

        self.state_dir.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        self._context = self._pw.chromium.launch_persistent_context(
            user_data_dir=str(self.state_dir),
            headless=self.headless,
            slow_mo=self.slow_mo_ms,
            viewport={"width": 1280, "height": 1600},
        )
        self.page = (
            self._context.pages[0] if self._context.pages
            else self._context.new_page()
        )
        self.page.set_default_timeout(15_000)
        return self

    def __exit__(self, *exc) -> None:
        if self._context is not None:
            self._context.close()
        if self._pw is not None:
            self._pw.stop()

    def goto(self, url: str) -> None:
        self.throttle.wait(url)
        self.page.goto(url, wait_until="domcontentloaded")
        # Let client-side rendering settle; ATS boards hydrate their forms.
        try:
            self.page.wait_for_load_state("networkidle", timeout=8_000)
        except Exception:
            pass  # a busy page is not a broken page

    def screenshot(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(path), full_page=True)
        return path
