"""Build the fixture corpus: real Greenhouse application pages, saved.

    .venv/bin/python scripts/fetch_fixtures.py [N]

Pulls one posting per board from the public JSON API (politely, 1 rps),
renders each application page in Chromium, and saves the post-hydration HTML
plus a manifest. The corpus is what makes prompt and serializer changes show
their regressions in seconds instead of in production.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests

from jobpilot.agent.browser import BrowserSession
from jobpilot.ats import detect_adapter

# Companies with public Greenhouse boards; a slug that 404s is skipped.
SLUGS = [
    "gitlab", "datadog", "cloudflare", "figma", "discord", "duolingo",
    "brex", "gusto", "benchling", "samsara", "sourcegraph", "mixpanel",
    "vercel", "webflow", "airtable", "attentive", "carta", "chainlinklabs",
    "lattice", "postman", "remotecom", "docker", "grammarly", "ramp",
    "flexport", "amplitude", "retool", "scaleai", "anduril", "wiz",
]

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "greenhouse"
API = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"


def pick_jobs(n: int, per_board: int = 2):
    """Only hosted-board URLs — company career sites wrap the form in ways
    a fixture can't capture, and the corpus needs pages with real forms."""
    picked = []
    for slug in SLUGS:
        if len(picked) >= n:
            break
        try:
            resp = requests.get(API.format(slug=slug), timeout=15)
            if resp.status_code != 200:
                continue
            jobs = [j for j in resp.json().get("jobs", [])
                    if "greenhouse.io" in j.get("absolute_url", "")]
            jobs.sort(key=lambda j: "engineer" not in j.get("title", "").lower())
            for job in jobs[:per_board]:
                picked.append({"slug": slug, "title": job["title"],
                               "url": job["absolute_url"]})
        except requests.RequestException:
            continue
        time.sleep(1.0)
    return picked[:n]


def main() -> int:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 25
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    jobs = pick_jobs(n)
    print(f"selected {len(jobs)} postings across boards")

    with BrowserSession(state_dir=Path(".jobpilot/fixtures-browser")) as session:
        for i, job in enumerate(jobs):
            name = f"{job['slug']}_{i:02d}"
            try:
                session.goto(job["url"])
                adapter = detect_adapter(job["url"], session.page)
                prep = adapter.prepare(session) if adapter else None
                html = session.page.content()
                (OUT / f"{name}.html").write_text(html, encoding="utf-8")
                manifest.append({
                    "name": name, **job,
                    "form_found": bool(prep and prep.ok),
                    "final_url": session.page.url,
                })
                print(f"  saved {name} ({len(html)//1024} KB, "
                      f"form={'yes' if prep and prep.ok else 'NO'}) {job['title'][:50]}")
            except Exception as exc:
                print(f"  FAILED {name}: {exc}")
                manifest.append({"name": name, **job, "error": str(exc)[:200]})

    (OUT / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"manifest: {len(manifest)} entries -> {OUT/'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
