from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from flask import (
    Blueprint,
    Response,
    current_app,
    jsonify,
    request,
    send_from_directory,
)

from services.availability_service import verify_and_fetch_job_details
from services.validation_service import normalize_text

jobs_bp = Blueprint("jobs", __name__)


def classify_track(title: str | None) -> str:
    norm = normalize_text(title)
    data_keywords = (
        "data",
        "scientist",
        "analyst",
        "analytics",
        "machine learning",
        "ai engineer",
        "ai developer",
        "ai software",
        "applied ai",
        "ai agent",
        "ml engineer",
        "ai ml",
        "deep learning",
        "nlp",
        "llm",
        "generative ai",
        "mlops",
        "aml",
    )
    if any(k in norm for k in data_keywords):
        return "data"
    return "development"


def sanitize_record_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return None
    try:
        if pd.isna(val):
            return None
    except TypeError:
        pass
    return val


def sanitize_records(records: Sequence[Mapping[Any, Any]]) -> list[dict[str, Any]]:
    cleaned_records = []
    for rec in records:
        cleaned = {str(k): sanitize_record_value(v) for k, v in rec.items()}
        cleaned["track"] = classify_track(cleaned.get("title"))
        for json_col in (
            "score_breakdown",
            "alternate_sources",
            "required_skills",
            "preferred_skills",
        ):
            raw_val = cleaned.get(json_col)
            if isinstance(raw_val, str) and raw_val.strip():
                try:
                    cleaned[f"{json_col}_parsed"] = json.loads(raw_val)
                except Exception:
                    cleaned[f"{json_col}_parsed"] = None
        cleaned_records.append(cleaned)
    return cleaned_records


@jobs_bp.route("/api/dashboard-summary")
def dashboard_summary():
    svc = current_app.extensions["jobspy"]
    db = svc["db"]
    apps = svc["applications"]
    search = svc["search"]

    df = db.fetch_all(min_score=0)
    app_stats = apps.get_stats()
    recent_runs = search.list_runs(limit=5)

    if df.empty:
        return jsonify(
            {
                "total_jobs": 0,
                "newly_discovered_24h": 0,
                "eligible_jobs": 0,
                "high_match_jobs": 0,
                "saved_jobs": app_stats.get("saved", 0),
                "applied_jobs": app_stats.get("applied", 0),
                "interviews": app_stats.get("interview", 0),
                "platform_distribution": {"linkedin": 0, "naukri": 0, "indeed": 0},
                "recent_runs": recent_runs,
            }
        )

    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    newly_24h = int((df["first_seen_at"].astype(str) >= cutoff).sum())
    eligible_cnt = int(
        df["eligibility_status"].isin(["eligible", "likely_eligible"]).sum()
    )
    high_match_cnt = int((df["relevance_score"].fillna(0) >= 80).sum())
    plat_counts = df["site"].value_counts().to_dict()

    return jsonify(
        {
            "total_jobs": int(len(df)),
            "newly_discovered_24h": newly_24h,
            "eligible_jobs": eligible_cnt,
            "high_match_jobs": high_match_cnt,
            "saved_jobs": app_stats.get("saved", 0),
            "applied_jobs": app_stats.get("applied", 0),
            "interviews": app_stats.get("interview", 0),
            "platform_distribution": {
                "linkedin": int(plat_counts.get("linkedin", 0)),
                "naukri": int(plat_counts.get("naukri", 0)),
                "indeed": int(plat_counts.get("indeed", 0)),
            },
            "recent_runs": recent_runs,
        }
    )


@jobs_bp.route("/api/jobs")
def get_jobs() -> Any:
    svc = current_app.extensions["jobspy"]
    db = svc["db"]
    db_path: Path = svc["db_path"]
    if not db_path.exists():
        return (
            jsonify([])
            if request.args.get("paginated") != "1"
            else jsonify(
                {"items": [], "total": 0, "page": 1, "page_size": 24, "total_pages": 1}
            )
        )

    min_score = int(request.args.get("min_score", 0))
    site = request.args.get("site")
    if site in (None, "", "all"):
        site = None

    df = db.fetch_all(min_score=min_score, site=site)
    records = sanitize_records(df.to_dict("records"))

    # Optional server-side filters
    track = request.args.get("track")
    if track and track != "all":
        records = [r for r in records if r.get("track") == track]

    eligibility = request.args.get("eligibility")
    if eligibility and eligibility != "all":
        if eligibility == "entry_level":
            records = [
                r
                for r in records
                if r.get("eligibility_status") != "not_eligible"
                and r.get("fresher_category") != "experienced"
            ]
        elif eligibility == "fresher_only":
            records = [
                r
                for r in records
                if r.get("eligibility_status") in ("eligible", "likely_eligible")
                or r.get("fresher_category") in ("confirmed", "likely")
            ]
        else:
            records = [r for r in records if r.get("eligibility_status") == eligibility]

    availability = request.args.get("availability")
    if availability and availability != "all":
        records = [r for r in records if r.get("availability_status") == availability]

    app_status = request.args.get("application_status")
    if app_status and app_status != "all":
        records = [r for r in records if r.get("application_status") == app_status]
    elif not request.args.get("include_hidden"):
        records = [r for r in records if r.get("application_status") != "hidden"]

    loc_filter = (request.args.get("location") or "").strip().lower()
    if loc_filter and loc_filter != "all":
        if loc_filter == "remote":
            records = [
                r
                for r in records
                if r.get("is_remote") or r.get("work_mode") == "remote"
            ]
        else:
            aliases = {
                "bangalore": ("bangalore", "bengaluru", "karnataka"),
                "bengaluru": ("bangalore", "bengaluru", "karnataka"),
                "hyderabad": ("hyderabad", "secunderabad", "telangana"),
            }.get(loc_filter, (loc_filter,))
            records = [
                r
                for r in records
                if any(a in str(r.get("location") or "").lower() for a in aliases)
            ]

    hours_old = request.args.get("hours_old")
    if hours_old and hours_old != "all":
        try:
            max_h = int(hours_old)
            max_days = max(1, math.ceil(max_h / 24))
            today_utc = datetime.now(timezone.utc).date()
            filtered_by_date = []
            for r in records:
                raw_d = r.get("date_posted")
                if not raw_d:
                    # Do NOT fall back to first_seen_at: unknown posting dates
                    # must not pass strict freshness filters like Last 24 Hours.
                    continue
                try:
                    posted_d = datetime.fromisoformat(str(raw_d)[:10]).date()
                    if (today_utc - posted_d).days <= max_days:
                        filtered_by_date.append(r)
                except ValueError:
                    continue
            records = filtered_by_date
        except ValueError:
            pass

    q = (request.args.get("search") or "").strip().lower()
    if q:
        records = [
            r
            for r in records
            if q in str(r.get("title") or "").lower()
            or q in str(r.get("company") or "").lower()
            or q in str(r.get("location") or "").lower()
            or q in str(r.get("skills") or "").lower()
            or q in str(r.get("description") or "").lower()
        ]

    sort_by = request.args.get("sort", "score")
    if sort_by == "date_posted":
        records.sort(key=lambda r: str(r.get("date_posted") or ""), reverse=True)
    elif sort_by == "first_seen":
        records.sort(key=lambda r: str(r.get("first_seen_at") or ""), reverse=True)
    else:
        records.sort(
            key=lambda r: (
                int(r.get("relevance_score") or 0),
                str(r.get("date_posted") or ""),
            ),
            reverse=True,
        )

    if request.args.get("paginated") != "1":
        return jsonify(records)

    page = max(1, int(request.args.get("page", 1)))
    page_size = min(100, max(1, int(request.args.get("page_size", 24))))
    total = len(records)
    total_pages = max(1, math.ceil(total / page_size))
    start = (page - 1) * page_size
    return jsonify(
        {
            "items": records[start : start + page_size],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }
    )


@jobs_bp.route("/api/jobs/<job_id>")
def get_job_detail(job_id: str):
    db = current_app.extensions["jobspy"]["db"]
    job = db.get_job_by_id(job_id)
    if not job:
        return jsonify({"error": f"Job '{job_id}' not found"}), 404
    cleaned = sanitize_records([job])[0]
    cleaned["sources"] = job.get("sources", [])
    return jsonify(cleaned)


@jobs_bp.route("/api/jobs/<job_id>/fetch-details", methods=["POST"])
def fetch_job_details_on_demand(job_id: str):
    db = current_app.extensions["jobspy"]["db"]
    job = db.get_job_by_id(job_id)
    if not job:
        return jsonify({"error": f"Job '{job_id}' not found"}), 404

    result = verify_and_fetch_job_details(job)
    updated = db.update_job_details(
        job_id=job_id,
        availability_status=result["availability_status"],
        last_verified_at=result["last_verified_at"],
        description=result.get("description"),
    )
    cleaned = sanitize_records([updated or job])[0]
    cleaned["sources"] = (updated or job).get("sources", [])
    cleaned["verification_message"] = result.get("message")
    return jsonify(cleaned)


@jobs_bp.route("/api/export-csv")
def export_csv() -> Any:
    svc = current_app.extensions["jobspy"]
    db = svc["db"]
    db_path: Path = svc["db_path"]
    csv_path = db_path.parent / "jobs.csv"
    all_df = db.fetch_all(min_score=0)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    all_df.to_csv(csv_path, index=False, encoding="utf-8")
    return send_from_directory(
        csv_path.parent.resolve(), csv_path.name, as_attachment=True
    )


@jobs_bp.route("/api/export-json")
def export_json():
    db = current_app.extensions["jobspy"]["db"]
    all_df = db.fetch_all(min_score=0)
    cleaned = sanitize_records(all_df.to_dict("records"))
    return Response(
        json.dumps(cleaned, indent=2, default=str),
        mimetype="application/json",
        headers={"Content-Disposition": "attachment; filename=jobs_export.json"},
    )


@jobs_bp.route("/api/database/reset", methods=["POST"])
def reset_database_endpoint():
    svc = current_app.extensions["jobspy"]
    db = svc["db"]
    search_mgr = svc["search"]
    data = request.json or {}

    if not data.get("confirm"):
        return (
            jsonify(
                {
                    "error": "Explicit confirm=true is required to delete or reset database data."
                }
            ),
            400,
        )

    active = search_mgr.has_active_run()
    if active:
        return (
            jsonify(
                {
                    "error": f"Cannot reset database while search run '{active['id']}' is active. Cancel it first."
                }
            ),
            409,
        )

    mode = str(data.get("mode") or "jobs_only").strip().lower()
    try:
        result = db.reset_database(mode=mode)
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
