"""FastAPI service for JobPilot.

    uvicorn jobpilot.api:app --reload
    # then open http://127.0.0.1:8000

The dashboard at ``/`` calls ``/api/search``, which runs the same scraper
sources the CLI uses and — when Supabase is configured — persists what it
finds. Source ``fetch()`` is synchronous and network-bound, so it is pushed
to a worker thread rather than blocking the event loop.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from .config import Settings, get_settings
from .models import Job, SaveResult
from .sources import REGISTRY, get_source
from .storage import SupabaseJobRepository, SupabaseNotConfigured

log = logging.getLogger(__name__)

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

app = FastAPI(
    title="JobPilot",
    version="0.3.0",
    summary="Job ingestion and agentic application preparation (dry-run by default).",
)


class SearchResponse(BaseModel):
    count: int
    jobs: list[Job]
    persisted: Optional[SaveResult] = None
    source: str
    query: str


class HealthResponse(BaseModel):
    status: str = "ok"
    sources: list[str]
    supabase: bool = Field(description="Whether a Supabase store is configured")


@app.get("/health", response_model=HealthResponse)
async def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(
        sources=sorted(REGISTRY),
        supabase=settings.supabase_enabled,
    )


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request=request,
        name="index.html",
        context={"sources": sorted(REGISTRY)},
    )


@app.get("/api/search", response_model=SearchResponse)
async def search(
    query: str = Query(..., min_length=1, description="Search terms"),
    location: str = Query("", description="Location filter"),
    source: str = Query("remoteok", description="Job board to scrape"),
    limit: int = Query(25, ge=1, le=100),
    persist: bool = Query(True, description="Store results when Supabase is configured"),
    settings: Settings = Depends(get_settings),
) -> SearchResponse:
    if source not in REGISTRY:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown source '{source}'. Available: {', '.join(sorted(REGISTRY))}",
        )

    try:
        board = get_source(source)
        jobs = await run_in_threadpool(
            lambda: list(board.fetch(query, location, limit))
        )
    except Exception as exc:  # upstream board failed — surface it cleanly
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    saved: Optional[SaveResult] = None
    if persist and settings.supabase_enabled and jobs:
        try:
            repo = SupabaseJobRepository(settings=settings)
            saved = await run_in_threadpool(repo.save_jobs, jobs)
        except SupabaseNotConfigured:
            saved = None
        except Exception:
            # Persistence is not what the caller asked for; log and still
            # return the postings rather than failing the whole search.
            log.exception("Failed to persist %d job(s) to Supabase", len(jobs))
            saved = None

    return SearchResponse(
        count=len(jobs), jobs=jobs, persisted=saved, source=source, query=query
    )


# ------------------------------------------------------------------ runs ----
# The agent drives a real browser and blocks for minutes; runs execute on a
# worker thread and are inspected through the run store.

import threading

from .agent.loop import RunConfig, run_application
from .agent.profile import Profile
from .agent.store import get_run_store


class StartRunRequest(BaseModel):
    apply_url: str = Field(min_length=8, pattern=r"^https?://")
    job_title: str = ""
    job_company: str = ""
    profile_path: str = "profile.yaml"
    step_budget: int = Field(40, ge=1, le=100)
    # Dry run is the default and the API offers no way to disable it: a
    # live submission is a deliberate, human, CLI-flagged act.


class StartRunResponse(BaseModel):
    run_id: str
    status: str = "running"
    dry_run: bool = True


def _execute_run(config: RunConfig, profile: Profile) -> None:
    try:
        run_application(config, profile)
    except Exception:
        log.exception("run crashed outside the loop's own handling")


@app.post("/api/runs", response_model=StartRunResponse, status_code=202)
async def start_run(req: StartRunRequest) -> StartRunResponse:
    try:
        profile = Profile.load(req.profile_path)
    except FileNotFoundError:
        raise HTTPException(
            status_code=400,
            detail=f"profile not found: {req.profile_path}. Copy "
                   "profile.example.yaml to profile.yaml and fill it in.",
        )
    import uuid as _uuid

    config = RunConfig(
        apply_url=req.apply_url, job_title=req.job_title,
        job_company=req.job_company, dry_run=True,
        step_budget=req.step_budget,
    )
    # Pre-create the id so the client can poll before the thread starts work.
    run_id = str(_uuid.uuid4())

    def _target() -> None:
        from .agent.store import RunRecord
        store = get_run_store()
        # run_application creates its own record; to keep one id visible to
        # the caller we pass a store wrapper that pins the id.
        class _PinnedStore:
            def __init__(self, inner): self._inner = inner
            def create_run(self, run):
                run.id = run_id
                return self._inner.create_run(run)
            def __getattr__(self, name): return getattr(self._inner, name)
        try:
            run_application(config, profile, store=_PinnedStore(store))
        except Exception:
            log.exception("run %s crashed", run_id)

    threading.Thread(target=_target, daemon=True).start()
    return StartRunResponse(run_id=run_id)


@app.get("/api/runs")
async def list_runs(limit: int = Query(20, ge=1, le=100)) -> list:
    store = await run_in_threadpool(get_run_store)
    runs = await run_in_threadpool(store.list_runs, limit)
    return [r.model_dump() for r in runs]


@app.get("/api/runs/{run_id}")
async def get_run(run_id: str, steps: bool = Query(True)) -> dict:
    store = await run_in_threadpool(get_run_store)
    run = await run_in_threadpool(store.get_run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"no run {run_id}")
    body = run.model_dump()
    if steps:
        recs = await run_in_threadpool(store.get_steps, run_id)
        body["steps"] = [
            {k: v for k, v in r.model_dump().items() if k != "snapshot"}
            for r in recs
        ]
    return body


def main() -> None:
    import uvicorn

    uvicorn.run("jobpilot.api:app", host="127.0.0.1", port=8000, reload=True)


if __name__ == "__main__":
    main()
