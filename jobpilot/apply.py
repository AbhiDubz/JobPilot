"""CLI entry point for a single application run.

    python -m jobpilot.apply <job_url> --profile profile.yaml
    python -m jobpilot.apply <job_url> --profile profile.yaml --live  # really submits

Dry run is the default: the agent fills the form, screenshots it, and stops
before the submit click. --live is the only way to change that.
"""
from __future__ import annotations

import argparse
import sys

from .agent.loop import RunConfig, run_application
from .agent.profile import Profile


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="jobpilot.apply",
        description="Run the application agent against one job posting.",
    )
    p.add_argument("url", help="Job posting or application URL")
    p.add_argument("--profile", default="profile.yaml",
                   help="Applicant profile YAML (default: profile.yaml)")
    p.add_argument("--title", default="", help="Job title, for the prompt")
    p.add_argument("--company", default="", help="Company name, for the prompt")
    p.add_argument("--budget", type=int, default=40, help="Max steps")
    p.add_argument("--model", default="", help="Gemini model override")
    p.add_argument("--headed", action="store_true",
                   help="Show the browser window")
    p.add_argument("--live", action="store_true",
                   help="DISABLE the dry-run gate and actually submit. "
                        "Most ATS terms prohibit automated submission — "
                        "the default (dry run) prepares the application "
                        "for your review instead.")
    return p


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        profile = Profile.load(args.profile)
    except FileNotFoundError:
        print(f"Profile not found: {args.profile}\n"
              "Copy profile.example.yaml to profile.yaml and edit it.",
              file=sys.stderr)
        return 1

    if args.live:
        print("WARNING: --live disables the dry-run gate. The agent will "
              "actually submit.", file=sys.stderr)

    from .agent.browser import BrowserSession

    with BrowserSession(headless=not args.headed) as session:
        outcome = run_application(
            RunConfig(
                apply_url=args.url, job_title=args.title,
                job_company=args.company, dry_run=not args.live,
                step_budget=args.budget, model=args.model,
            ),
            profile,
            session=session,
        )

    print(f"run {outcome.run_id}: {outcome.status} "
          f"({outcome.steps_used} steps, "
          f"{outcome.invalid_actions} invalid, "
          f"{outcome.verification_failures} verification failures)")
    if outcome.reason:
        print(f"  reason: {outcome.reason}")
    if outcome.screenshot:
        print(f"  screenshot: {outcome.screenshot}")
    return 0 if outcome.status in ("ready_to_submit", "submitted") else 2


if __name__ == "__main__":
    raise SystemExit(main())
