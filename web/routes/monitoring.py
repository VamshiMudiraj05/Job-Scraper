from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from evaluation.metrics import (
    DEFAULT_DATASET_PATH,
    evaluate_dataset,
    get_latest_evaluations,
)

monitoring_bp = Blueprint("monitoring", __name__)


@monitoring_bp.route("/api/platform-health", methods=["GET"])
def platform_health():
    health = current_app.extensions["jobspy"]["health"]
    return jsonify(health.get_health_summary())


@monitoring_bp.route("/api/evaluation/reports", methods=["GET"])
def evaluation_reports():
    db_path = current_app.extensions["jobspy"]["db_path"]
    return jsonify(get_latest_evaluations(db_path))


@monitoring_bp.route("/api/evaluation/run", methods=["POST"])
def run_evaluation():
    db_path = current_app.extensions["jobspy"]["db_path"]
    data = request.json or {}
    dataset = data.get("dataset_path") or DEFAULT_DATASET_PATH
    result = evaluate_dataset(dataset_path=dataset, db_path=db_path)
    return jsonify(result)


@monitoring_bp.route("/api/scheduler/status", methods=["GET"])
def scheduler_status():
    scheduler = current_app.extensions["jobspy"]["scheduler"]
    return jsonify(scheduler.status())


@monitoring_bp.route("/api/scheduler/trigger", methods=["POST"])
def scheduler_trigger():
    scheduler = current_app.extensions["jobspy"]["scheduler"]
    try:
        run = scheduler.trigger_incremental_now()
        return jsonify(run), 202
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 409
