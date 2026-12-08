"""Trace replay and the store round-trip, model-free."""
from __future__ import annotations

from jobpilot.agent.replay import replay
from jobpilot.agent.store import RunRecord, SqliteRunStore, StepRecord

SNAPSHOT = {
    "url": "https://x.test", "title": "Apply", "captcha": False,
    "elements": [
        {"ref": "e1", "tag": "input", "type": "text", "label": "Name"},
    ],
}


def _stored_run(tmp_path, raw_output: str, outcome: str):
    store = SqliteRunStore(tmp_path / "runs.db")
    run = store.create_run(RunRecord(apply_url="https://x.test",
                                     status="ready_to_submit"))
    store.add_step(StepRecord(
        run_id=run.id, step_index=0, snapshot=SNAPSHOT,
        raw_model_output=raw_output, outcome=outcome,
    ))
    return store, run


def test_replay_agrees_with_a_clean_trace(tmp_path):
    store, run = _stored_run(
        tmp_path, '{"op": "fill", "ref": "e1", "value": "Alex"}', "ok")
    summary = replay(run.id, store=store, verbose=False)
    assert summary["validation_agrees"] == 1
    assert summary["validation_diverged"] == 0


def test_replay_flags_divergence_when_validation_tightens(tmp_path):
    # Stored as ok back then; today's validator rejects the hallucinated ref.
    store, run = _stored_run(
        tmp_path, '{"op": "fill", "ref": "e99", "value": "x"}', "ok")
    summary = replay(run.id, store=store, verbose=False)
    assert summary["validation_diverged"] == 1
