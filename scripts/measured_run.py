"""The measured run: N real Greenhouse postings, dry-run, taxonomy out.

    .venv/bin/python scripts/measured_run.py [N] [--workers K]

Every run is dry — the gate stops before any submit click. Outcomes and
failure categories aggregate into docs/measured_run.md; the raw traces are
in the run store, replayable step by step. This is the denominator behind
any claim the README makes.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jobpilot.agent.browser import BrowserSession
from jobpilot.agent.loop import RunConfig, run_application
from jobpilot.agent.profile import Profile

SLUGS = [
    "gitlab", "datadog", "cloudflare", "figma", "discord", "duolingo",
    "brex", "gusto", "benchling", "samsara", "sourcegraph", "mixpanel",
    "vercel", "webflow", "airtable", "attentive", "carta", "chainlinklabs",
    "lattice", "postman", "remotecom", "docker", "grammarly", "ramp",
    "flexport", "amplitude", "retool", "scaleai", "anduril", "wiz",
]


def pick_postings(n: int):
    import requests

    picked = []
    for slug in SLUGS:
        if len(picked) >= n:
            break
        try:
            resp = requests.get(
                f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
                timeout=15)
            if resp.status_code != 200:
                continue
            jobs = resp.json().get("jobs", [])
            job = next(
                (j for j in jobs if "engineer" in j.get("title", "").lower()),
                jobs[0] if jobs else None)
            if job:
                picked.append({"slug": slug, "title": job["title"],
                               "url": job["absolute_url"]})
        except Exception:
            continue
        time.sleep(1.0)
    return picked


def one_run(post: dict, budget: int, profile: Profile) -> dict:
    started = time.monotonic()
    try:
        with BrowserSession(
            state_dir=Path(f".jobpilot/measured/{post['slug']}")
        ) as session:
            outcome = run_application(
                RunConfig(apply_url=post["url"], job_title=post["title"],
                          job_company=post["slug"], dry_run=True,
                          step_budget=budget),
                profile, session=session)
        return {
            **post, "run_id": outcome.run_id, "status": outcome.status,
            "steps": outcome.steps_used, "reason": outcome.reason[:200],
            "invalid_actions": outcome.invalid_actions,
            "verification_failures": outcome.verification_failures,
            "wall_s": round(time.monotonic() - started, 1),
        }
    except Exception as exc:
        return {**post, "run_id": "", "status": "harness_error",
                "steps": 0, "reason": f"{type(exc).__name__}: {exc}"[:200],
                "invalid_actions": 0, "verification_failures": 0,
                "wall_s": round(time.monotonic() - started, 1)}


CATEGORY_LABELS = {
    "ready_to_submit": "completed (gated before submit)",
    "needs_human": "handed to a human",
    "failed": "failed",
    "budget_exhausted": "step budget exhausted",
    "harness_error": "harness error",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("n", nargs="?", type=int, default=30)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--budget", type=int, default=30)
    ap.add_argument("--profile", default="profile.yaml")
    args = ap.parse_args()

    profile = Profile.load(args.profile)
    postings = pick_postings(args.n)
    print(f"measured run over {len(postings)} postings, "
          f"{args.workers} workers, budget {args.budget}, DRY RUN")

    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(one_run, p, args.budget, profile): p
                   for p in postings}
        for fut in as_completed(futures):
            r = fut.result()
            results.append(r)
            print(f"  [{len(results):2d}/{len(postings)}] {r['slug']:14s} "
                  f"{r['status']:18s} steps={r['steps']:2d} "
                  f"inv={r['invalid_actions']} vfail={r['verification_failures']} "
                  f"{r['wall_s']:6.1f}s  {r['reason'][:60]}")

    results.sort(key=lambda r: r["slug"])
    by_status = collections.Counter(r["status"] for r in results)
    completed = by_status.get("ready_to_submit", 0)
    total_steps = sum(r["steps"] for r in results)
    total_invalid = sum(r["invalid_actions"] for r in results)
    total_vfail = sum(r["verification_failures"] for r in results)

    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    lines = [
        "# Measured run",
        "",
        f"Date: {datetime.now(timezone.utc).date().isoformat()} · "
        f"dry-run (submit gated) · step budget {args.budget} · "
        f"model gemini-2.5-flash · synthetic test profile",
        "",
        f"**{completed} of {len(results)} Greenhouse applications completed "
        "end-to-end in dry-run** — every required field filled and verified, "
        "run gated at the submit click with a full-form screenshot.",
        "",
        "| outcome | count |",
        "|---|---|",
    ]
    for status, count in by_status.most_common():
        lines.append(f"| {CATEGORY_LABELS.get(status, status)} | {count} |")
    if total_steps:
        lines += [
            "",
            f"Aggregate: {total_steps} agent steps · "
            f"invalid-action rate {total_invalid/total_steps:.1%} · "
            f"verification-failure rate {total_vfail/total_steps:.1%}",
        ]
    lines += ["", "## Failure taxonomy", ""]
    fails = [r for r in results if r["status"] != "ready_to_submit"]
    if fails:
        lines += ["| board | outcome | steps | reason |", "|---|---|---|---|"]
        for r in fails:
            lines.append(f"| {r['slug']} | {r['status']} | {r['steps']} "
                         f"| {r['reason'][:120]} |")
    else:
        lines.append("None in this run.")
    lines += ["", "## Per-run detail", "",
              "| board | title | status | steps | invalid | vfail | wall |",
              "|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(
            f"| {r['slug']} | {r['title'][:38]} | {r['status']} | {r['steps']} "
            f"| {r['invalid_actions']} | {r['verification_failures']} "
            f"| {r['wall_s']}s |")
    lines += ["", "Raw traces: every step of every run is in the run store "
              "(`runs` / `run_steps`), replayable with "
              "`python -m jobpilot.agent.replay <run_id>`.", ""]
    (docs / "measured_run.md").write_text("\n".join(lines), encoding="utf-8")
    (docs / "measured_run.json").write_text(
        json.dumps(results, indent=2), encoding="utf-8")
    print(f"\n{completed}/{len(results)} ready_to_submit; "
          f"report -> docs/measured_run.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
