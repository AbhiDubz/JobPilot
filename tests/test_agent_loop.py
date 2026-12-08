"""The full loop against the local fixture form, with a scripted selector.

No model, no network: proves the loop's own guarantees — validation retry,
verification, the dry-run gate, budget exhaustion, the grounding refusal
path — independent of what Gemini happens to emit.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from jobpilot.agent.actions import WireAction
from jobpilot.agent.llm import LLMUsage
from jobpilot.agent.loop import RunConfig, run_application
from jobpilot.agent.profile import Profile
from jobpilot.agent.store import SqliteRunStore
from jobpilot.ats.base import ATSAdapter, PrepareResult

FIXTURE = (Path(__file__).parent / "fixtures" / "local_form.html").as_uri()

pytestmark = pytest.mark.browser


class LocalAdapter(ATSAdapter):
    name = "local"

    def prepare(self, session):
        return PrepareResult()

    def is_submit(self, element):
        return element.get("tag") == "button" and \
            "submit" in (element.get("label") or "").lower()


class ScriptedSelector:
    """Feeds a fixed list of wire actions; fails the test if exhausted."""

    model = "scripted"

    def __init__(self, script):
        self.script = list(script)
        self.seen_feedback = []

    def select(self, ctx):
        self.seen_feedback.append(ctx.feedback)
        assert self.script, "script exhausted — loop asked for more actions"
        wire = self.script.pop(0)
        return wire.model_dump_json(), wire, LLMUsage()


@pytest.fixture
def session():
    from jobpilot.agent.browser import BrowserSession

    with BrowserSession(state_dir=Path(".jobpilot/test-browser")) as s:
        yield s


@pytest.fixture
def store(tmp_path):
    return SqliteRunStore(tmp_path / "runs.db")


def _refs(session):
    from jobpilot.agent.serializer import serialize
    session.goto(FIXTURE)
    snap = serialize(session.page)
    return {e["label"]: e["ref"] for e in snap.elements}, snap


PROFILE = Profile(full_name="Alex Sample", email="alex@example.com")


def test_happy_path_ends_gated_not_submitted(session, store):
    refs, _ = _refs(session)
    outcome = run_application(
        RunConfig(apply_url=FIXTURE, job_title="SWE", job_company="Test Co"),
        PROFILE,
        session=session,
        store=store,
        adapter=LocalAdapter(),
        selector=ScriptedSelector([
            WireAction(op="fill", ref=refs["First Name *"], value="Alex"),
            WireAction(op="fill", ref=refs["Last Name *"], value="Sample"),
            WireAction(op="fill", ref=refs["Email"], value="alex@example.com"),
            WireAction(op="select", ref=refs["Country *"], option="United States"),
            WireAction(op="click", ref=refs["I agree to the terms"]),
            WireAction(op="fill", ref=refs["Work authorization"],
                       value="Authorized to work in the US"),
            WireAction(op="click", ref=refs["Submit application"]),
        ]),
    )
    assert outcome.status == "ready_to_submit"        # gate held
    assert outcome.verification_failures == 0
    assert outcome.invalid_actions == 0
    assert Path(outcome.screenshot).is_file()          # evidence captured

    steps = store.get_steps(outcome.run_id)
    assert len(steps) == 7
    assert steps[0].action["kind"] == "fill"
    assert steps[-1].result == {"gated": "dry_run submit intercepted"}
    assert all(s.snapshot for s in steps)              # replayable


def test_invalid_ref_is_rejected_fed_back_and_retried(session, store):
    refs, _ = _refs(session)
    scripted = ScriptedSelector([
        WireAction(op="fill", ref="e999", value="x"),           # hallucinated
        WireAction(op="fill", ref=refs["First Name *"], value="Alex"),
        WireAction(op="finish", reason="stopping for the test"),
    ])
    outcome = run_application(
        RunConfig(apply_url=FIXTURE), PROFILE,
        session=session, store=store, adapter=LocalAdapter(),
        selector=scripted,
    )
    assert outcome.status == "ready_to_submit"
    assert outcome.invalid_actions == 1
    assert "not in the current page" in scripted.seen_feedback[1]
    outcomes = [s.outcome for s in store.get_steps(outcome.run_id)]
    assert outcomes == ["invalid_action", "ok", "ok"]


def test_ungrounded_question_stops_the_run(session, store):
    outcome = run_application(
        RunConfig(apply_url=FIXTURE), PROFILE,
        session=session, store=store, adapter=LocalAdapter(),
        selector=ScriptedSelector([
            WireAction(op="request_human",
                       reason="Form asks for expected salary; not in profile."),
        ]),
    )
    assert outcome.status == "needs_human"
    assert "salary" in outcome.reason


def test_budget_bounds_a_looping_model(session, store):
    refs, _ = _refs(session)
    filler = [WireAction(op="fill", ref=refs["First Name *"], value=f"try{i}")
              for i in range(50)]
    outcome = run_application(
        RunConfig(apply_url=FIXTURE, step_budget=5), PROFILE,
        session=session, store=store, adapter=LocalAdapter(),
        selector=ScriptedSelector(filler),
    )
    assert outcome.status == "budget_exhausted"
    assert outcome.steps_used == 5


def test_flailing_model_fails_fast(session, store):
    bad = [WireAction(op="fill", ref="e999", value="x") for _ in range(10)]
    outcome = run_application(
        RunConfig(apply_url=FIXTURE), PROFILE,
        session=session, store=store, adapter=LocalAdapter(),
        selector=ScriptedSelector(bad),
    )
    assert outcome.status == "failed"
    assert "consecutive invalid" in outcome.reason


def test_malformed_model_output_is_retried_not_fatal(session, store):
    from jobpilot.agent.llm import LLMUsage, MalformedModelOutput

    class FlakySelector:
        model = "flaky"
        calls = 0

        def select(self, ctx):
            type(self).calls += 1
            if type(self).calls == 1:
                raise MalformedModelOutput(
                    "not json at all", ValueError("Invalid JSON"))
            return ('{"op":"finish","reason":"done"}',
                    WireAction(op="finish", reason="done"), LLMUsage())

    outcome = run_application(
        RunConfig(apply_url=FIXTURE), PROFILE,
        session=session, store=store, adapter=LocalAdapter(),
        selector=FlakySelector(),
    )
    assert outcome.status == "ready_to_submit"     # recovered
    assert outcome.invalid_actions == 1
    steps = store.get_steps(outcome.run_id)
    assert steps[0].outcome == "invalid_action"
    assert steps[0].raw_model_output == "not json at all"  # preserved for replay
