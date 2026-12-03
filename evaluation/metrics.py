from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from migrations.schema_v2 import run_migrations
from services.deduplication_service import generate_vacancy_key
from services.eligibility_service import assess_candidate_eligibility
from services.matching_service import score_job
from services.validation_service import normalize_job_record, normalize_text

DEFAULT_DATASET_PATH = (
    Path(__file__).resolve().parent / "datasets" / "benchmark_sample.json"
)
REPORTS_DIR = Path(__file__).resolve().parent / "reports"


def _field_match(extracted: Any, expected: Any) -> bool:
    if expected is None:
        return True
    return normalize_text(str(extracted or "")) == normalize_text(str(expected))


def evaluate_dataset(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """
    Evaluate extraction, eligibility, relevance matching, and deduplication
    against a labelled benchmark dataset. Reports actual measured metrics only.
    """
    path = Path(dataset_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    listings: list[dict[str, Any]] = payload.get("listings", [])
    dup_pairs: list[dict[str, Any]] = payload.get("duplicate_pairs", [])

    per_platform: dict[str, dict[str, Any]] = {}
    overall = {
        "total_samples": len(listings),
        "title_correct": 0,
        "company_correct": 0,
        "location_correct": 0,
        "experience_correct": 0,
        "eligibility_correct": 0,
        "url_valid": 0,
        "tp_relevant": 0,
        "fp_relevant": 0,
        "fn_relevant": 0,
        "tn_relevant": 0,
        "missing_description": 0,
        "missing_date": 0,
        "missing_experience": 0,
    }

    for item in listings:
        plat = str(item.get("site") or "unknown").lower()
        p_stats = per_platform.setdefault(
            plat,
            {
                "samples": 0,
                "title_correct": 0,
                "company_correct": 0,
                "location_correct": 0,
                "experience_correct": 0,
                "eligibility_correct": 0,
                "url_valid": 0,
                "tp": 0,
                "fp": 0,
                "fn": 0,
                "tn": 0,
                "missing_description": 0,
                "missing_date": 0,
                "missing_experience": 0,
            },
        )
        p_stats["samples"] += 1

        raw = item["raw"]
        expected = item["expected"]
        norm = normalize_job_record(raw)
        elig = assess_candidate_eligibility(
            title=norm["title"],
            description=norm.get("description"),
            experience_range=norm.get("experience_range"),
            job_type=norm.get("employment_type"),
            candidate_experience_years=0.5,
        )
        scored = score_job(norm)

        if _field_match(norm.get("title"), expected.get("title")):
            overall["title_correct"] += 1
            p_stats["title_correct"] += 1
        if _field_match(norm.get("company"), expected.get("company")):
            overall["company_correct"] += 1
            p_stats["company_correct"] += 1
        if _field_match(norm.get("location"), expected.get("location")):
            overall["location_correct"] += 1
            p_stats["location_correct"] += 1

        exp_min_ok = elig.min_experience_years == expected.get("min_experience_years")
        if exp_min_ok:
            overall["experience_correct"] += 1
            p_stats["experience_correct"] += 1

        if elig.status == expected.get("eligibility_status"):
            overall["eligibility_correct"] += 1
            p_stats["eligibility_correct"] += 1

        url_ok = bool(norm.get("clean_url", "").startswith("http"))
        if url_ok:
            overall["url_valid"] += 1
            p_stats["url_valid"] += 1

        pred_rel = bool(scored["passed_threshold"])
        exp_rel = bool(expected.get("should_recommend"))
        if pred_rel and exp_rel:
            overall["tp_relevant"] += 1
            p_stats["tp"] += 1
        elif pred_rel and not exp_rel:
            overall["fp_relevant"] += 1
            p_stats["fp"] += 1
        elif not pred_rel and exp_rel:
            overall["fn_relevant"] += 1
            p_stats["fn"] += 1
        else:
            overall["tn_relevant"] += 1
            p_stats["tn"] += 1

        if not norm.get("description"):
            overall["missing_description"] += 1
            p_stats["missing_description"] += 1
        if not norm.get("date_posted"):
            overall["missing_date"] += 1
            p_stats["missing_date"] += 1
        if elig.min_experience_years is None:
            overall["missing_experience"] += 1
            p_stats["missing_experience"] += 1

    # Duplicate detection precision & recall on labelled pairs
    dup_tp = dup_fp = dup_fn = dup_tn = 0
    for pair in dup_pairs:
        a, b = pair["job_a"], pair["job_b"]
        pred_dup = generate_vacancy_key(
            a.get("company"), a.get("title"), a.get("location")
        ) == generate_vacancy_key(
            b.get("company"), b.get("title"), b.get("location")
        ) and a.get("requisition_id") == b.get("requisition_id")
        exp_dup = bool(pair["is_duplicate"])
        if pred_dup and exp_dup:
            dup_tp += 1
        elif pred_dup and not exp_dup:
            dup_fp += 1
        elif not pred_dup and exp_dup:
            dup_fn += 1
        else:
            dup_tn += 1

    def _pct(num: int, den: int) -> float:
        return round(num * 100.0 / den, 2) if den > 0 else 0.0

    n = overall["total_samples"]
    platform_metrics: dict[str, Any] = {}
    for plat, ps in per_platform.items():
        m = ps["samples"]
        platform_metrics[plat] = {
            "sample_size": m,
            "title_accuracy_pct": _pct(ps["title_correct"], m),
            "company_accuracy_pct": _pct(ps["company_correct"], m),
            "location_accuracy_pct": _pct(ps["location_correct"], m),
            "experience_extraction_accuracy_pct": _pct(ps["experience_correct"], m),
            "eligibility_classification_accuracy_pct": _pct(
                ps["eligibility_correct"], m
            ),
            "relevance_precision_pct": _pct(ps["tp"], ps["tp"] + ps["fp"]),
            "relevance_recall_pct": _pct(ps["tp"], ps["tp"] + ps["fn"]),
            "url_validity_pct": _pct(ps["url_valid"], m),
            "missing_description_pct": _pct(ps["missing_description"], m),
            "missing_date_pct": _pct(ps["missing_date"], m),
        }

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "benchmark_name": payload.get("name", path.stem),
        "benchmark_type": payload.get("dataset_type", "labelled_offline_fixture"),
        "evaluated_at": now_iso,
        "sample_size": n,
        "duplicate_pairs_evaluated": len(dup_pairs),
        "limitations": payload.get(
            "limitations",
            "Offline labelled fixture benchmark; live platform coverage depends on network access and board rate limits.",
        ),
        "overall": {
            "title_accuracy_pct": _pct(overall["title_correct"], n),
            "company_accuracy_pct": _pct(overall["company_correct"], n),
            "location_accuracy_pct": _pct(overall["location_correct"], n),
            "experience_extraction_accuracy_pct": _pct(
                overall["experience_correct"], n
            ),
            "eligibility_classification_accuracy_pct": _pct(
                overall["eligibility_correct"], n
            ),
            "relevance_precision_pct": _pct(
                overall["tp_relevant"], overall["tp_relevant"] + overall["fp_relevant"]
            ),
            "relevance_recall_pct": _pct(
                overall["tp_relevant"], overall["tp_relevant"] + overall["fn_relevant"]
            ),
            "duplicate_precision_pct": _pct(dup_tp, dup_tp + dup_fp),
            "duplicate_recall_pct": _pct(dup_tp, dup_tp + dup_fn),
            "url_validity_pct": _pct(overall["url_valid"], n),
            "missing_description_pct": _pct(overall["missing_description"], n),
            "missing_date_pct": _pct(overall["missing_date"], n),
        },
        "platforms": platform_metrics,
    }

    report_md = render_markdown_report(result)
    result["report_markdown"] = report_md

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "latest_evaluation.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    (REPORTS_DIR / "latest_evaluation.md").write_text(report_md, encoding="utf-8")

    if db_path:
        run_migrations(db_path)
        with sqlite3.connect(str(db_path), timeout=20.0) as conn:
            conn.execute(
                """
                INSERT INTO evaluation_runs (
                    benchmark_name, platform, sample_size, metrics_json, report_markdown, created_at
                ) VALUES (?, 'all', ?, ?, ?, ?)
                """,
                (
                    result["benchmark_name"],
                    n,
                    json.dumps(result),
                    report_md,
                    now_iso,
                ),
            )
            conn.commit()

    return result


def render_markdown_report(result: dict[str, Any]) -> str:
    ov = result["overall"]
    lines = [
        f"# Evaluation Report: {result['benchmark_name']}",
        "",
        f"- **Evaluated At:** {result['evaluated_at']}",
        f"- **Dataset Type:** {result['benchmark_type']}",
        f"- **Sample Size:** {result['sample_size']} labelled listings, {result['duplicate_pairs_evaluated']} duplicate pairs",
        f"- **Limitations:** {result['limitations']}",
        "",
        "## Overall Metrics",
        "",
        "| Metric | Measured Result |",
        "| :--- | ---: |",
        f"| Job Title Extraction Accuracy | {ov['title_accuracy_pct']}% |",
        f"| Company Extraction Accuracy | {ov['company_accuracy_pct']}% |",
        f"| Location Extraction Accuracy | {ov['location_accuracy_pct']}% |",
        f"| Experience Extraction Accuracy | {ov['experience_extraction_accuracy_pct']}% |",
        f"| Fresher Eligibility Accuracy | {ov['eligibility_classification_accuracy_pct']}% |",
        f"| Relevance Precision | {ov['relevance_precision_pct']}% |",
        f"| Relevance Recall | {ov['relevance_recall_pct']}% |",
        f"| Duplicate Detection Precision | {ov['duplicate_precision_pct']}% |",
        f"| Duplicate Detection Recall | {ov['duplicate_recall_pct']}% |",
        f"| Application URL Validity | {ov['url_validity_pct']}% |",
        "",
        "## Platform Breakdown",
        "",
        "| Platform | Samples | Title Acc | Eligibility Acc | Precision | Recall | Missing Desc |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for plat, pm in result["platforms"].items():
        lines.append(
            f"| {plat.title()} | {pm['sample_size']} | {pm['title_accuracy_pct']}% | {pm['eligibility_classification_accuracy_pct']}% | {pm['relevance_precision_pct']}% | {pm['relevance_recall_pct']}% | {pm['missing_description_pct']}% |"
        )
    return "\n".join(lines)


def get_latest_evaluations(
    db_path: str | Path, limit: int = 10
) -> list[dict[str, Any]]:
    run_migrations(db_path)
    with sqlite3.connect(str(db_path), timeout=20.0) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM evaluation_runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["metrics"] = json.loads(d["metrics_json"])
            out.append(d)
        return out
