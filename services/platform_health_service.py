from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from migrations.schema_v2 import run_migrations

PLATFORMS = ("linkedin", "naukri", "indeed")


class PlatformHealthService:
    """Tracks platform reliability, extraction quality, and error diagnostics."""

    def __init__(self, db_path: str | Path = "output/jobs.db") -> None:
        self.db_path = Path(db_path)
        run_migrations(self.db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=20.0)
        conn.row_factory = sqlite3.Row
        return conn

    def record_event(
        self,
        platform: str,
        status: str,
        run_id: str | None = None,
        jobs_extracted: int = 0,
        duration_seconds: float = 0.0,
        missing_fields: dict[str, int] | None = None,
        error_message: str | None = None,
    ) -> None:
        mf = missing_fields or {}
        now_iso = datetime.now(timezone.utc).isoformat()
        sanitized_err = str(error_message)[:500] if error_message else None
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO platform_health_events (
                    platform, run_id, status, jobs_extracted, duration_seconds,
                    missing_url_count, missing_company_count, missing_location_count,
                    missing_description_count, missing_date_count, error_message, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    platform.lower(),
                    run_id,
                    status,
                    int(jobs_extracted),
                    float(duration_seconds),
                    int(mf.get("job_url", 0)),
                    int(mf.get("company", 0)),
                    int(mf.get("location", 0)),
                    int(mf.get("description", 0)),
                    int(mf.get("date_posted", 0)),
                    sanitized_err,
                    now_iso,
                ),
            )
            conn.commit()

    def get_health_summary(self) -> dict[str, Any]:
        summary: dict[str, Any] = {}
        with self._connect() as conn:
            for plat in PLATFORMS:
                events = conn.execute(
                    """
                    SELECT * FROM platform_health_events
                    WHERE platform = ?
                    ORDER BY id DESC
                    LIMIT 100
                    """,
                    (plat,),
                ).fetchall()
                ev_list = [dict(e) for e in events]

                total_events = len(ev_list)
                success_statuses = {"ok", "success", "no_jobs", "partial"}
                success_events = [e for e in ev_list if e["status"] in success_statuses]
                failed_events = [
                    e for e in ev_list if e["status"] not in success_statuses
                ]

                total_jobs = sum(int(e["jobs_extracted"] or 0) for e in ev_list)
                avg_dur = (
                    round(
                        sum(float(e["duration_seconds"] or 0.0) for e in ev_list)
                        / total_events,
                        2,
                    )
                    if total_events
                    else 0.0
                )

                def _pct(
                    col: str,
                    events_slice: list[dict[str, Any]] = ev_list,
                    jobs_cnt: int = total_jobs,
                ) -> float:
                    if jobs_cnt <= 0:
                        return 0.0
                    return round(
                        sum(int(e[col] or 0) for e in events_slice) * 100.0 / jobs_cnt,
                        1,
                    )

                status_counts: dict[str, int] = {}
                for e in ev_list:
                    st = e["status"]
                    status_counts[st] = status_counts.get(st, 0) + 1

                # Also inspect stored jobs baseline counts per platform
                db_row = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt,
                           SUM(CASE WHEN description IS NULL OR description = '' THEN 1 ELSE 0 END) AS miss_desc,
                           SUM(CASE WHEN date_posted IS NULL OR date_posted = '' THEN 1 ELSE 0 END) AS miss_date,
                           SUM(CASE WHEN company IS NULL OR company = '' THEN 1 ELSE 0 END) AS miss_comp
                    FROM jobs WHERE site = ?
                    """,
                    (plat,),
                ).fetchone()

                summary[plat] = {
                    "platform": plat,
                    "total_checks": total_events,
                    "success_rate": round(len(success_events) * 100.0 / total_events, 1)
                    if total_events
                    else None,
                    "last_success_at": success_events[0]["recorded_at"]
                    if success_events
                    else None,
                    "last_failure_at": failed_events[0]["recorded_at"]
                    if failed_events
                    else None,
                    "jobs_extracted": total_jobs,
                    "stored_jobs_count": int(db_row["cnt"] or 0) if db_row else 0,
                    "avg_duration_seconds": avg_dur,
                    "parsing_failures": status_counts.get("extraction_failed", 0),
                    "network_failures": status_counts.get("unavailable", 0),
                    "auth_requirements": status_counts.get("auth_required", 0),
                    "rate_limits": status_counts.get("rate_limited", 0),
                    "status_breakdown": status_counts,
                    "missing_field_rates": {
                        "company_pct": _pct("missing_company_count"),
                        "location_pct": _pct("missing_location_count"),
                        "description_pct": _pct("missing_description_count"),
                        "date_posted_pct": _pct("missing_date_count"),
                    },
                    "stored_missing_rates": {
                        "description_pct": round(
                            (db_row["miss_desc"] or 0) * 100.0 / db_row["cnt"], 1
                        )
                        if db_row and db_row["cnt"]
                        else 0.0,
                        "date_posted_pct": round(
                            (db_row["miss_date"] or 0) * 100.0 / db_row["cnt"], 1
                        )
                        if db_row and db_row["cnt"]
                        else 0.0,
                        "company_pct": round(
                            (db_row["miss_comp"] or 0) * 100.0 / db_row["cnt"], 1
                        )
                        if db_row and db_row["cnt"]
                        else 0.0,
                    },
                    "recent_errors": [
                        {
                            "status": e["status"],
                            "message": e["error_message"],
                            "recorded_at": e["recorded_at"],
                        }
                        for e in failed_events[:5]
                    ],
                }
        return summary
