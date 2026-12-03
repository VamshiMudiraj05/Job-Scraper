from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

integration_bp = Blueprint("integration", __name__, url_prefix="/api/v1/integration")


@integration_bp.route("/health", methods=["GET"])
def integration_health():
    return jsonify(
        {
            "service": "job-scraper-india",
            "api_version": "v1",
            "auto_submit_enabled": False,
            "requires_explicit_user_confirmation": True,
        }
    )


@integration_bp.route("/naukri/candidates", methods=["GET"])
def naukri_candidate_jobs():
    """
    Provide eligible, high-match, saved/shortlisted Naukri jobs to the external
    Naukri Job Application Agent. Never submits applications automatically.
    """
    svc = current_app.extensions["jobspy"]
    db = svc["db"]
    min_score = int(request.args.get("min_score", 70))
    status_filter = request.args.get("status", "saved")

    df = db.fetch_all(min_score=min_score, site="naukri")
    if df.empty:
        return jsonify({"jobs": [], "count": 0})

    rows = df.to_dict("records")
    filtered = [
        {
            "id": r["id"],
            "source_job_id": r.get("source_job_id"),
            "title": r["title"],
            "company": r.get("company"),
            "location": r.get("location"),
            "job_url": r["job_url"],
            "job_url_direct": r.get("job_url_direct"),
            "relevance_score": r.get("relevance_score"),
            "eligibility_status": r.get("eligibility_status"),
            "application_status": r.get("application_status"),
        }
        for r in rows
        if r.get("eligibility_status") in ("eligible", "likely_eligible")
        and (status_filter == "all" or r.get("application_status") == status_filter)
    ]
    return jsonify({"jobs": filtered, "count": len(filtered)})


@integration_bp.route("/profile", methods=["GET"])
def integration_profile():
    ps = current_app.extensions["jobspy"]["profile"]
    prof = ps.get_profile()
    prefs = ps.get_preferences()
    return jsonify(
        {
            "name": prof.get("name"),
            "email": prof.get("email"),
            "experience_years": prof.get("experience_years"),
            "experience_label": prof.get("experience_label"),
            "graduation_year": prof.get("graduation_year"),
            "skills": prof.get("skills", []),
            "preferred_locations": prefs.get("preferred_locations", []),
            "expected_salary": prefs.get("expected_salary", ""),
        }
    )


@integration_bp.route("/applications/<job_id>/confirm", methods=["POST"])
def confirm_external_application(job_id: str):
    """
    Record an application outcome reported by the external Naukri Application Agent.
    Requires explicit user_confirmed=true so applications are never auto-marked.
    """
    data = request.json or {}
    if not data.get("user_confirmed"):
        return (
            jsonify(
                {
                    "error": "Explicit user_confirmed=true is required to update application status."
                }
            ),
            400,
        )

    apps = current_app.extensions["jobspy"]["applications"]
    try:
        updated = apps.upsert_application(
            job_id,
            {
                "status": data.get("status", "applied"),
                "notes": data.get("notes", "Confirmed via Naukri Application Agent"),
                "applied_at": data.get("applied_at"),
                "confirm_applied": True,
            },
        )
        return jsonify(updated)
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
