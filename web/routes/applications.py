from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

applications_bp = Blueprint("applications", __name__)


@applications_bp.route("/api/applications", methods=["GET"])
def list_applications():
    status = request.args.get("status")
    apps = current_app.extensions["jobspy"]["applications"]
    return jsonify(apps.list_applications(status=status))


@applications_bp.route("/api/applications/stats", methods=["GET"])
def application_stats():
    apps = current_app.extensions["jobspy"]["applications"]
    return jsonify(apps.get_stats())


@applications_bp.route("/api/applications/<job_id>", methods=["PUT", "POST"])
def update_application(job_id: str):
    apps = current_app.extensions["jobspy"]["applications"]
    try:
        updated = apps.upsert_application(job_id, request.json or {})
        return jsonify(updated)
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
