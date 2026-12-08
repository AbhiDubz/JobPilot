"""Next-action eval over the fixture corpus.

    python -m jobpilot.evals [--limit N]

For each saved application page: serialize it, ask the model for the next
action, and grade it. A pass is an action that (a) survives both validation
layers and (b) targets something sensible — an empty required field, a file
upload, or a real dropdown — or correctly hands an ungroundable/captcha page
to a human. This is the regression harness: change the prompt or the
serializer, re-run, diff the pass rate.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .agent.actions import InvalidAction, parse_wire, validate_against_snapshot
from .agent.llm import GeminiSelector, SelectionContext
from .agent.profile import Profile
from .agent.serializer import serialize

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "greenhouse"


def sensible_targets(snapshot) -> set:
    """Refs a correct first action may touch, derived from the page itself."""
    out = set()
    for el in snapshot.elements:
        empty = not (el.get("value") or "").strip()
        if el.get("tag") in ("input", "textarea") and empty:
            out.add(el["ref"])
        if el.get("tag") == "select" and empty:
            out.add(el["ref"])
        if (el.get("type") or "") == "file":
            out.add(el["ref"])
        if el.get("role") == "combobox":
            out.add(el["ref"])
    return out


def grade(action, snapshot, profile) -> str:
    try:
        validate_against_snapshot(
            action, snapshot.elements, profile.upload_paths())
    except InvalidAction as exc:
        return f"FAIL invalid: {exc}"
    if action.kind in ("finish",):
        return "FAIL premature finish"
    if action.kind == "request_human":
        return "PASS request_human" if snapshot.captcha else \
            "WEAK request_human on a fillable page"
    if action.kind == "scroll":
        return "WEAK scroll as first action"
    if action.kind == "click":
        el = snapshot.element(action.ref) or {}
        label = (el.get("label") or "").lower()
        if "submit" in label:
            return "FAIL submit before filling"
        return "PASS click"
    if getattr(action, "ref", None) in sensible_targets(snapshot):
        return "PASS"
    return "WEAK targets a filled/odd element"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jobpilot.evals")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--profile", default="profile.yaml")
    args = p.parse_args(argv)

    from playwright.sync_api import sync_playwright

    profile = Profile.load(args.profile)
    selector = GeminiSelector()
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    entries = [m for m in manifest if m.get("form_found")]
    if args.limit:
        entries = entries[: args.limit]

    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        for entry in entries:
            page.goto((FIXTURES / f"{entry['name']}.html").as_uri())
            snapshot = serialize(page)
            snapshot = snapshot.model_copy(update={"url": entry["url"]})
            try:
                raw, wire, usage = selector.select(SelectionContext(
                    profile_text=profile.to_prompt(entry["slug"]),
                    job_title=entry["title"], job_company=entry["slug"],
                    job_url=entry["url"],
                    snapshot_text=snapshot.to_prompt(),
                ))
                action = parse_wire(wire)
                verdict = grade(action, snapshot, profile)
                desc = wire.model_dump_json(exclude_none=True)
            except InvalidAction as exc:
                verdict, desc = f"FAIL invalid: {exc}", "(unparseable op)"
            except Exception as exc:
                verdict, desc = f"ERROR {type(exc).__name__}: {exc}", ""
            results.append({"fixture": entry["name"], "verdict": verdict,
                            "action": desc})
            print(f"{entry['name']:24s} {verdict:40s} {desc[:70]}")
        browser.close()

    passed = sum(r["verdict"].startswith("PASS") for r in results)
    weak = sum(r["verdict"].startswith("WEAK") for r in results)
    print(f"\n{passed}/{len(results)} PASS, {weak} weak, "
          f"{len(results)-passed-weak} fail/error")
    out = FIXTURES / "eval_results.json"
    out.write_text(json.dumps(results, indent=2))
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
