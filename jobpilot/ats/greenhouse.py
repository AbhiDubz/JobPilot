"""Greenhouse adapter.

Board flavors seen in the wild:

* ``job-boards.greenhouse.io/{slug}/jobs/{id}`` — current hosted board; the
  application form renders on the job page itself.
* ``boards.greenhouse.io/{slug}/jobs/{id}`` — older hosted board, form at
  the bottom of the page (``#application_form`` / ``#application``).
* Company career sites embedding ``boards.greenhouse.io/embed/job_app`` in
  an iframe (``#grnhse_app``). The iframe is same-page but cross-origin for
  us, so the quirk handling is: pull the iframe's src and navigate to the
  form directly.

Quirk the agent itself handles: GH custom questions render as plain labeled
inputs/selects/textareas, so no special casing — that's the point of the
generic serializer. Submit is the literal button text "Submit application".
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .base import ATSAdapter, PrepareResult

_HOSTS = ("job-boards.greenhouse.io", "boards.greenhouse.io",
          "job-boards.eu.greenhouse.io", "boards.eu.greenhouse.io")


class GreenhouseAdapter(ATSAdapter):
    name = "greenhouse"

    @staticmethod
    def matches(url: str, page=None) -> bool:
        if any(h in url for h in _HOSTS):
            return True
        if page is not None:
            try:
                return page.locator(
                    "#grnhse_app, iframe[src*='greenhouse.io']"
                ).count() > 0
            except Exception:
                return False
        return False

    def prepare(self, session) -> PrepareResult:
        page = session.page
        # Embedded board (company career site wrapping the GH form in an
        # iframe): jump to the form URL itself. Only off greenhouse hosts —
        # GH's own pages carry third-party iframes whose src merely *mentions*
        # greenhouse.io (Google API proxies encode the parent URL), and
        # following those navigates the run into a dead end.
        try:
            on_gh = any(h in urlparse(page.url).netloc for h in _HOSTS)
            if not on_gh:
                iframe = page.locator("iframe[src*='greenhouse.io']").first
                if iframe.count() > 0:
                    src = iframe.get_attribute("src") or ""
                    if src.startswith("https://boards.greenhouse.io") or \
                            "/embed/job_app" in src:
                        session.goto(src)
        except Exception:
            pass

        # New hosted boards put the form behind an "Apply" tab/button.
        try:
            if page.locator("#application, #application_form, form").count() == 0 \
                    or not self._has_form_fields(page):
                btn = page.get_by_role(
                    "link", name=re.compile(r"^apply", re.I)).first
                if btn.count() == 0:
                    btn = page.get_by_role(
                        "button", name=re.compile(r"^apply", re.I)).first
                if btn.count() > 0:
                    btn.click()
                    page.wait_for_load_state("domcontentloaded")
                    page.wait_for_timeout(500)
        except Exception:
            pass

        if not self._has_form_fields(page):
            return PrepareResult(
                ok=False,
                reason="could not locate an application form on the page",
                category="no_form_found",
            )
        return PrepareResult()

    @staticmethod
    def _has_form_fields(page) -> bool:
        try:
            return page.locator(
                "input[type='text']:visible, input[type='email']:visible,"
                " textarea:visible"
            ).count() >= 2
        except Exception:
            return False

    def is_submit(self, element: dict) -> bool:
        if element.get("tag") != "button":
            return False
        label = (element.get("label") or "").lower()
        return bool(re.search(r"submit\s+application|^submit$", label))
