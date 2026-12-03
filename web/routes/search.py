from __future__ import annotations

import json
import time

from flask import (
    Blueprint,
    Response,
    current_app,
    jsonify,
    request,
    stream_with_context,
)

search_bp = Blueprint("search", __name__)


@search_bp.route("/api/search-runs", methods=["GET"])
def list_search_runs():
    limit = int(request.args.get("limit", 20))
    mgr = current_app.extensions["jobspy"]["search"]
    return jsonify(mgr.list_runs(limit=limit))


@search_bp.route("/api/search-runs", methods=["POST"])
def create_search_run():
    data = request.json or {}
    mgr = current_app.extensions["jobspy"]["search"]
    try:
        run = mgr.start_run(
            platforms=data.get("platforms") or data.get("sites"),
            categories=data.get("categories"),
            roles=data.get("roles"),
            locations=data.get("locations")
            or ([data["location"]] if data.get("location") else None),
            hours_old=data.get("hours_old"),
            is_remote=bool(data.get("is_remote", False)),
            fresher_only=bool(data.get("fresher_only", False)),
            entry_level_only=bool(data.get("entry_level_only", True)),
            min_score=data.get("min_score"),
            results_wanted=int(data.get("results_wanted", 15)),
            job_type=data.get("job_type"),
            fetch_description=bool(data.get("fetch_description", False)),
            keyword_filter=str(data.get("keyword_filter", "")),
            trigger_type=str(data.get("trigger_type", "manual")),
        )
        return jsonify(run), 202
    except RuntimeError as exc:
        active = mgr.has_active_run()
        return jsonify({"error": str(exc), "active_run": active}), 409


@search_bp.route("/api/search-runs/<run_id>", methods=["GET"])
def get_search_run(run_id: str):
    mgr = current_app.extensions["jobspy"]["search"]
    run = mgr.get_run(run_id)
    if not run:
        return jsonify({"error": f"Search run '{run_id}' not found"}), 404
    return jsonify(run)


@search_bp.route("/api/search-runs/<run_id>/cancel", methods=["POST"])
def cancel_search_run(run_id: str):
    mgr = current_app.extensions["jobspy"]["search"]
    run = mgr.cancel_run(run_id)
    if not run:
        return jsonify({"error": f"Search run '{run_id}' not found"}), 404
    return jsonify(run)


@search_bp.route("/api/search-runs/<run_id>/stream", methods=["GET"])
def stream_search_run(run_id: str):
    mgr = current_app.extensions["jobspy"]["search"]

    def _generate():
        while True:
            run = mgr.get_run(run_id)
            if not run:
                yield f"data: {json.dumps({'error': 'not_found'})}\n\n"
                break
            yield f"data: {json.dumps(run)}\n\n"
            if run["status"] in ("completed", "cancelled", "failed"):
                break
            time.sleep(0.8)

    return Response(stream_with_context(_generate()), mimetype="text/event-stream")


@search_bp.route("/api/scrape", methods=["POST"])
def legacy_scrape():
    """Async wrapper replacing blocking custom scrape endpoint."""
    data = request.json or {}
    mgr = current_app.extensions["jobspy"]["search"]
    keyword = str(data.get("keyword") or "Java Developer").strip()
    location = str(data.get("location") or "Hyderabad, Telangana, India").strip()
    try:
        run = mgr.start_run(
            platforms=data.get("sites", ["linkedin", "naukri", "indeed"]),
            roles=[keyword],
            locations=[location],
            results_wanted=int(data.get("results_wanted", 15)),
            hours_old=int(data.get("hours_old", 72)),
            is_remote=bool(data.get("is_remote", False)),
            fresher_only=bool(data.get("fresher_only", False)),
            entry_level_only=bool(data.get("entry_level_only", False)),
            min_score=int(data.get("min_score", 70)),
            trigger_type="custom",
        )
        return jsonify({"status": "started", "run_id": run["id"], "run": run}), 202
    except RuntimeError as exc:
        return jsonify({"error": str(exc), "active_run": mgr.has_active_run()}), 409


@search_bp.route("/api/scrape-category", methods=["POST"])
def legacy_scrape_category():
    """Async wrapper replacing blocking category scrape endpoint."""
    data = request.json or {}
    mgr = current_app.extensions["jobspy"]["search"]
    category = str(data.get("category") or "all").lower()
    categories = data.get("categories") or [category]
    location = str(data.get("location") or "Hyderabad, Telangana, India").strip()
    try:
        run = mgr.start_run(
            platforms=data.get("sites", ["linkedin", "naukri", "indeed"]),
            categories=categories,
            roles=data.get("roles"),
            locations=[location],
            results_wanted=int(data.get("results_per_title", 15)),
            hours_old=int(data.get("hours_old", 24)),
            is_remote=bool(data.get("is_remote", False)),
            fresher_only=bool(data.get("fresher_only", False)),
            entry_level_only=bool(data.get("entry_level_only", True)),
            min_score=int(data.get("min_score", 70)),
            keyword_filter=str(data.get("keyword_filter", "")),
            trigger_type="category",
        )
        return jsonify({"status": "started", "run_id": run["id"], "run": run}), 202
    except RuntimeError as exc:
        return jsonify({"error": str(exc), "active_run": mgr.has_active_run()}), 409
