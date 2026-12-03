from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from services.profile_service import parse_resume_bytes

profile_bp = Blueprint("profile", __name__)


@profile_bp.route("/api/profile", methods=["GET"])
def get_profile():
    ps = current_app.extensions["jobspy"]["profile"]
    return jsonify(ps.get_profile())


@profile_bp.route("/api/profile", methods=["PUT", "POST"])
def update_profile():
    ps = current_app.extensions["jobspy"]["profile"]
    updated = ps.update_profile(request.json or {})
    return jsonify(updated)


@profile_bp.route("/api/preferences", methods=["GET"])
def get_preferences():
    ps = current_app.extensions["jobspy"]["profile"]
    return jsonify(ps.get_preferences())


@profile_bp.route("/api/preferences", methods=["PUT", "POST"])
def update_preferences():
    ps = current_app.extensions["jobspy"]["profile"]
    updated = ps.update_preferences(request.json or {})
    return jsonify(updated)


@profile_bp.route("/api/categories", methods=["GET"])
def get_categories():
    ps = current_app.extensions["jobspy"]["profile"]
    return jsonify(ps.get_effective_categories())


@profile_bp.route("/api/categories", methods=["PUT", "POST"])
def update_categories():
    ps = current_app.extensions["jobspy"]["profile"]
    updated = ps.update_categories(request.json or {})
    return jsonify(updated)


@profile_bp.route("/api/resume/parse", methods=["POST"])
def parse_resume():
    if "file" not in request.files:
        return jsonify({"error": "No resume file uploaded"}), 400
    uploaded = request.files["file"]
    filename = uploaded.filename or ""
    if not filename:
        return jsonify({"error": "Empty filename"}), 400
    try:
        parsed = parse_resume_bytes(filename, uploaded.read())
        return jsonify(parsed)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"Failed to parse resume: {exc}"}), 422


@profile_bp.route("/api/resume/apply", methods=["POST"])
def apply_reviewed_resume():
    ps = current_app.extensions["jobspy"]["profile"]
    data = request.json or {}
    updated = ps.update_profile(
        {
            "email": data.get("email", ps.get_profile().get("email", "")),
            "skills": data.get("skills", []),
            "resume_filename": data.get("filename"),
            "resume_parsed": data,
        }
    )
    return jsonify(updated)
