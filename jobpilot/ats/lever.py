"""Lever adapter.

``jobs.lever.co/{slug}/{id}`` is the posting; the form lives at
``.../apply``. Quirk: Lever parses an uploaded resume and prefills fields
from it — after an Upload the page mutates on its own, which is why
verification re-reads the element instead of assuming stability. Submit is
"Submit application" (``button.template-btn-submit``); an hCaptcha often
guards it, which the loop turns into needs_human rather than attempting.
"""
from __future__ import annotations

import re

from .base import ATSAdapter, PrepareResult


class LeverAdapter(ATSAdapter):
    name = "lever"

    @staticmethod
    def matches(url: str, page=None) -> bool:
        return "jobs.lever.co" in url or "jobs.eu.lever.co" in url

    def prepare(self, session) -> PrepareResult:
        page = session.page
        url = page.url
        if not url.rstrip("/").endswith("/apply"):
            try:
                btn = page.get_by_role(
                    "link", name=re.compile(r"apply", re.I)).first
                if btn.count() > 0:
                    session.throttle.wait(url)
                    btn.click()
                    page.wait_for_load_state("domcontentloaded")
                else:
                    session.goto(url.rstrip("/") + "/apply")
            except Exception:
                session.goto(url.rstrip("/") + "/apply")

        try:
            page.wait_for_selector(
                "input[name='name'], input[name='email'], .application-form",
                timeout=10_000,
            )
        except Exception:
            return PrepareResult(
                ok=False,
                reason="Lever application form did not appear",
                category="no_form_found",
            )
        return PrepareResult()

    def is_submit(self, element: dict) -> bool:
        if element.get("tag") != "button":
            return False
        label = (element.get("label") or "").lower()
        return "submit application" in label or label == "submit"
