"""Trace replay: re-walk a stored run with zero model calls, zero network.

    python -m jobpilot.agent.replay <run_id>

Each persisted step carries the snapshot the model saw and the action it
chose, so a failure is investigable offline: the replay re-runs both
validation layers against the stored snapshot and flags any step where
today's code would now disagree with what happened — which is exactly what
you want to see after changing the serializer or the validator.
"""
from __future__ import annotations

import argparse
import sys

from .actions import InvalidAction, WireAction, parse_wire, \
    validate_against_snapshot
from .store import get_run_store


def replay(run_id: str, store=None, verbose: bool = True) -> dict:
    store = store or get_run_store()
    run = store.get_run(run_id)
    if run is None:
        raise SystemExit(f"no run {run_id!r} in the store")
    steps = store.get_steps(run_id)

    agree = disagree = 0
    for step in steps:
        if verbose:
            print(f"\n-- step {step.step_index}  [{step.outcome}]  "
                  f"{step.latency_ms}ms  {step.url}")
        if step.raw_model_output:
            try:
                wire = WireAction.model_validate_json(step.raw_model_output)
            except Exception as exc:
                print(f"   stored output no longer parses: {exc}")
                disagree += 1
                continue
            elements = (step.snapshot or {}).get("elements", [])
            try:
                action = parse_wire(wire)
                validate_against_snapshot(action, elements, None)
                now = "ok"
            except InvalidAction as exc:
                now = f"invalid_action ({exc})"
            then = step.outcome
            same = (now == "ok") == (then not in ("invalid_action",))
            agree += same
            disagree += not same
            if verbose:
                print(f"   action: {wire.model_dump_json(exclude_none=True)}")
                print(f"   then: {then}   now: {now}"
                      + ("" if same else "   <-- DIVERGED"))
                if step.error:
                    print(f"   error: {step.error}")

    summary = {
        "run_id": run_id, "status": run.status, "steps": len(steps),
        "validation_agrees": agree, "validation_diverged": disagree,
    }
    if verbose:
        print(f"\n{run.status}: {len(steps)} steps, "
              f"validation agrees on {agree}, diverged on {disagree}")
    return summary


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jobpilot.agent.replay")
    p.add_argument("run_id")
    args = p.parse_args(argv)
    summary = replay(args.run_id)
    return 0 if summary["validation_diverged"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
