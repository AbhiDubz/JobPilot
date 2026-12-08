"""SupabaseRunStore row shapes against a fake client — pins the schema
contract without network. The live path differs only in transport."""
from __future__ import annotations

from jobpilot.agent.store import RunRecord, StepRecord, SupabaseRunStore


class _Response:
    def __init__(self, data):
        self.data = data


class _FakeTable:
    def __init__(self, log, name):
        self.log, self.name = log, name
        self._rows = None
        self._filters = {}

    def insert(self, rows):
        self.log.append((self.name, "insert", rows))
        self._rows = rows
        return self

    def update(self, rows):
        self.log.append((self.name, "update", rows))
        return self

    def select(self, *_): return self
    def eq(self, col, val): self._filters[col] = val; return self
    def order(self, *a, **k): return self
    def limit(self, n): return self
    def execute(self): return _Response([])


class _FakeClient:
    def __init__(self):
        self.log = []

    def table(self, name):
        return _FakeTable(self.log, name)


def test_run_row_matches_postgres_schema():
    client = _FakeClient()
    store = SupabaseRunStore(client=client)
    run = RunRecord(apply_url="https://x.test", ats="greenhouse",
                    status="ready_to_submit")
    store.create_run(run)
    (_, _, row), = client.log
    # Columns that exist in public.runs; job_id FK is omitted deliberately.
    assert set(row) == {
        "id", "ats", "apply_url", "status", "dry_run", "step_budget",
        "steps_used", "failure_reason", "failure_category", "model",
        "final_screenshot", "started_at", "ended_at",
    }
    assert row["status"] == "ready_to_submit"     # enum value from 0002


def test_step_row_wraps_raw_output_as_jsonb():
    client = _FakeClient()
    SupabaseRunStore(client=client).add_step(StepRecord(
        run_id="r1", step_index=0, raw_model_output='{"op":"fill"}',
        outcome="verification_failed",
    ))
    (_, _, row), = client.log
    assert row["raw_model_output"] == {"text": '{"op":"fill"}'}
    assert row["outcome"] == "verification_failed"  # enum value
