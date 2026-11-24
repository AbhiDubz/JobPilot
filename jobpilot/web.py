"""Flask web dashboard for JobPilot: search job boards and track applications.

Run it with:

    pip install -r requirements.txt
    python -m jobpilot.web
    # then open http://127.0.0.1:5050

Port 5050 (not Flask's usual 5000) because macOS's AirPlay Receiver already
listens on 5000. Override with ``PORT=8000 python -m jobpilot.web``.

The page (templates/index.html) talks to the JSON API below, which reuses the
same scraper sources as the CLI. Saved jobs live in a local SQLite file
(see jobpilot/tracker.py).
"""
from __future__ import annotations

import os
from datetime import date

from flask import Flask, Response, jsonify, render_template, request

from .config import load_dotenv
from .models import Job
from .sources import REGISTRY, get_source
from .tracker import STATUSES, Tracker


def create_app(db_path: str | None = None) -> Flask:
    load_dotenv()
    app = Flask(__name__)
    tracker = Tracker(db_path or os.environ.get("JOBPILOT_DB") or None)
    app.config["TRACKER"] = tracker

    def error(message: str, code: int = 400):
        return jsonify(error=message), code

    # -- pages -------------------------------------------------------------
    @app.get("/")
    def index():
        return render_template("index.html", statuses=STATUSES)

    # -- search ------------------------------------------------------------
    @app.get("/api/sources")
    def sources():
        out = []
        for name in sorted(REGISTRY):
            src = get_source(name)
            problem = src.setup_problem()
            out.append({
                "name": name,
                "requires_credentials": src.requires_credentials,
                "ready": not problem,
                "problem": problem,
            })
        return jsonify(sources=out)

    @app.get("/api/search")
    def search():
        query = (request.args.get("query") or "").strip()
        location = (request.args.get("location") or "").strip()
        source_name = (request.args.get("source") or "remoteok").strip()
        try:
            limit = max(1, min(100, int(request.args.get("limit", 25))))
        except (TypeError, ValueError):
            limit = 25

        if not query:
            return error("Enter something to search for.")
        if source_name not in REGISTRY:
            return error(f"Unknown source: {source_name}")

        try:
            jobs = list(get_source(source_name).fetch(query, location, limit))
        except Exception as exc:  # surface a clean message to the UI
            return error(str(exc) or exc.__class__.__name__, 502)

        rows = [job.to_dict() for job in jobs]
        tracked = tracker.statuses_for([r["id"] for r in rows])
        for r in rows:
            r["status"] = tracked.get(r["id"], "")
        return jsonify(count=len(rows), jobs=rows)

    # -- tracker -----------------------------------------------------------
    @app.get("/api/jobs")
    def list_jobs():
        status = request.args.get("status") or None
        if status and status not in STATUSES:
            return error(f"Unknown status: {status}")
        return jsonify(jobs=tracker.list(status), counts=tracker.counts())

    @app.post("/api/jobs")
    def save_job():
        data = request.get_json(silent=True) or {}
        status = data.get("status") or "saved"
        try:
            row = tracker.save(Job.from_dict(data), status=status)
        except ValueError as exc:
            return error(str(exc))
        return jsonify(job=row, counts=tracker.counts()), 201

    @app.patch("/api/jobs/<job_id>")
    def update_job(job_id: str):
        data = request.get_json(silent=True) or {}
        notes = data.get("notes")
        if notes is not None and not isinstance(notes, str):
            return error("notes must be text")
        try:
            row = tracker.update(job_id, status=data.get("status"), notes=notes)
        except ValueError as exc:
            return error(str(exc))
        if row is None:
            return error("That job isn't in your tracker.", 404)
        return jsonify(job=row, counts=tracker.counts())

    @app.delete("/api/jobs/<job_id>")
    def delete_job(job_id: str):
        if not tracker.delete(job_id):
            return error("That job isn't in your tracker.", 404)
        return jsonify(ok=True, counts=tracker.counts())

    @app.get("/api/jobs/export.csv")
    def export_jobs():
        status = request.args.get("status") or None
        if status and status not in STATUSES:
            return error(f"Unknown status: {status}")
        name = f"jobpilot-{status or 'all'}-{date.today().isoformat()}.csv"
        return Response(
            tracker.to_csv(status),
            mimetype="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    return app


def main() -> None:
    app = create_app()
    port = int(os.environ.get("PORT", 5050))
    debug = os.environ.get("FLASK_DEBUG", "1") not in ("0", "false", "False")
    print(f" * JobPilot dashboard: http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=debug)


if __name__ == "__main__":
    main()
