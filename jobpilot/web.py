"""Flask web dashboard for JobPilot.

Run it with:

    pip install flask
    python -m jobpilot.web
    # then open http://127.0.0.1:5000

The page (templates/index.html) calls the JSON endpoint ``/api/search`` which
reuses the same scraper sources as the CLI.
"""
from __future__ import annotations

from flask import Flask, jsonify, render_template, request

from .sources import REGISTRY, get_source

app = Flask(__name__)


@app.get("/")
def index():
    return render_template("index.html", sources=sorted(REGISTRY))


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
        return jsonify(error="Enter something to search for."), 400
    if source_name not in REGISTRY:
        return jsonify(error=f"Unknown source: {source_name}"), 400

    try:
        source = get_source(source_name)
        jobs = list(source.fetch(query, location, limit))
    except Exception as exc:  # surface a clean message to the UI
        return jsonify(error=str(exc)), 502

    return jsonify(
        count=len(jobs),
        jobs=[job.to_dict() for job in jobs],
    )


def main() -> None:
    app.run(debug=True, port=5000)


if __name__ == "__main__":
    main()
