"""Run-state persistence: every step of every run, queryable.

Two backends with one shape: Supabase (Postgres) when configured, SQLite in
``.jobpilot/runs.db`` otherwise. The schema mirrors ``supabase/migrations``
— a run row plus one ``run_steps`` row per loop iteration carrying the
snapshot, the model's raw output, the validated action, the execution result,
the verification, latency, and token counts. Trace replay and the metrics
(invalid-action rate, verification-failure rate) are queries over this data.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, Field

from ..config import Settings, get_settings

TERMINAL_STATUSES = {
    "submitted", "ready_to_submit", "needs_human", "failed", "budget_exhausted"
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    job_id: Optional[str] = None
    ats: str = ""
    apply_url: str = ""
    status: str = "pending"
    dry_run: bool = True
    step_budget: int = 40
    steps_used: int = 0
    failure_reason: str = ""
    failure_category: str = ""
    model: str = ""
    final_screenshot: str = ""
    started_at: str = Field(default_factory=_now)
    ended_at: Optional[str] = None


class StepRecord(BaseModel):
    run_id: str
    step_index: int
    url: str = ""
    snapshot_hash: str = ""
    snapshot: Optional[dict] = None
    raw_model_output: Optional[str] = None
    action: Optional[dict] = None
    result: Optional[dict] = None
    verification: Optional[dict] = None
    outcome: str = "ok"   # ok | invalid_action | execution_failed | verification_failed
    error: str = ""
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    created_at: str = Field(default_factory=_now)


# ------------------------------------------------------------- SQLite ----

_SQLITE_SCHEMA = """
create table if not exists runs (
    id text primary key, job_id text, ats text, apply_url text,
    status text, dry_run integer, step_budget integer, steps_used integer,
    failure_reason text, failure_category text, model text,
    final_screenshot text, started_at text, ended_at text
);
create table if not exists run_steps (
    id integer primary key autoincrement,
    run_id text, step_index integer, url text, snapshot_hash text,
    snapshot text, raw_model_output text, action text, result text,
    verification text, outcome text, error text, latency_ms integer,
    prompt_tokens integer, completion_tokens integer, created_at text,
    unique (run_id, step_index)
);
"""


class SqliteRunStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path or ".jobpilot/runs.db")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SQLITE_SCHEMA)

    def create_run(self, run: RunRecord) -> RunRecord:
        d = run.model_dump()
        d["dry_run"] = int(d["dry_run"])
        self._conn.execute(
            "insert into runs values (:id,:job_id,:ats,:apply_url,:status,"
            ":dry_run,:step_budget,:steps_used,:failure_reason,"
            ":failure_category,:model,:final_screenshot,:started_at,:ended_at)",
            d,
        )
        self._conn.commit()
        return run

    def update_run(self, run: RunRecord) -> None:
        d = run.model_dump()
        d["dry_run"] = int(d["dry_run"])
        self._conn.execute(
            "update runs set status=:status, steps_used=:steps_used, "
            "failure_reason=:failure_reason, failure_category=:failure_category,"
            " final_screenshot=:final_screenshot, ended_at=:ended_at where id=:id",
            d,
        )
        self._conn.commit()

    def add_step(self, step: StepRecord) -> None:
        d = step.model_dump()
        for k in ("snapshot", "action", "result", "verification"):
            d[k] = json.dumps(d[k]) if d[k] is not None else None
        self._conn.execute(
            "insert into run_steps (run_id,step_index,url,snapshot_hash,"
            "snapshot,raw_model_output,action,result,verification,outcome,"
            "error,latency_ms,prompt_tokens,completion_tokens,created_at) "
            "values (:run_id,:step_index,:url,:snapshot_hash,:snapshot,"
            ":raw_model_output,:action,:result,:verification,:outcome,:error,"
            ":latency_ms,:prompt_tokens,:completion_tokens,:created_at)",
            d,
        )
        self._conn.commit()

    def get_run(self, run_id: str) -> Optional[RunRecord]:
        row = self._conn.execute(
            "select * from runs where id=?", (run_id,)
        ).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["dry_run"] = bool(d["dry_run"])
        return RunRecord(**d)

    def list_runs(self, limit: int = 50) -> List[RunRecord]:
        rows = self._conn.execute(
            "select * from runs order by started_at desc limit ?", (limit,)
        ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["dry_run"] = bool(d["dry_run"])
            out.append(RunRecord(**d))
        return out

    def get_steps(self, run_id: str) -> List[StepRecord]:
        rows = self._conn.execute(
            "select * from run_steps where run_id=? order by step_index",
            (run_id,),
        ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d.pop("id", None)
            for k in ("snapshot", "action", "result", "verification"):
                d[k] = json.loads(d[k]) if d[k] else None
            out.append(StepRecord(**d))
        return out


# ----------------------------------------------------------- Supabase ----


class SupabaseRunStore:
    """Same interface, rows land in public.runs / public.run_steps."""

    def __init__(self, client=None, settings: Optional[Settings] = None) -> None:
        if client is None:
            from ..storage.supabase_repo import make_client

            client = make_client(settings)
        self.client = client

    @staticmethod
    def _run_row(run: RunRecord) -> dict:
        d = run.model_dump()
        d.pop("job_id", None)  # FK: only set when the posting is in `jobs`
        return d

    def create_run(self, run: RunRecord) -> RunRecord:
        self.client.table("runs").insert(self._run_row(run)).execute()
        return run

    def update_run(self, run: RunRecord) -> None:
        d = self._run_row(run)
        run_id = d.pop("id")
        self.client.table("runs").update(d).eq("id", run_id).execute()

    def add_step(self, step: StepRecord) -> None:
        d = step.model_dump()
        d["raw_model_output"] = (
            {"text": d["raw_model_output"]} if d["raw_model_output"] else None
        )
        self.client.table("run_steps").insert(d).execute()

    def get_run(self, run_id: str) -> Optional[RunRecord]:
        resp = (
            self.client.table("runs").select("*").eq("id", run_id).execute()
        )
        if not resp.data:
            return None
        return RunRecord(**{k: v for k, v in resp.data[0].items()
                            if k in RunRecord.model_fields})

    def list_runs(self, limit: int = 50) -> List[RunRecord]:
        resp = (
            self.client.table("runs").select("*")
            .order("started_at", desc=True).limit(limit).execute()
        )
        return [
            RunRecord(**{k: v for k, v in row.items()
                         if k in RunRecord.model_fields})
            for row in (resp.data or [])
        ]

    def get_steps(self, run_id: str) -> List[StepRecord]:
        resp = (
            self.client.table("run_steps").select("*")
            .eq("run_id", run_id).order("step_index").execute()
        )
        out = []
        for row in resp.data or []:
            d = {k: v for k, v in row.items() if k in StepRecord.model_fields}
            raw = d.get("raw_model_output")
            if isinstance(raw, dict):
                d["raw_model_output"] = raw.get("text")
            out.append(StepRecord(**d))
        return out


def get_run_store(settings: Optional[Settings] = None):
    """Supabase when configured, SQLite otherwise. Same shape either way."""
    settings = settings or get_settings()
    if settings.supabase_enabled:
        return SupabaseRunStore(settings=settings)
    return SqliteRunStore()
