from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from migrations.schema_v2 import run_migrations

VALID_STATUSES = (
    "new",
    "saved",
    "applied",
    "assessment",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
    "hidden",
)


class ApplicationService:
    """Persistent application workflow manager preserving history across scrapes."""

    def __init__(self, db_path: str | Path = "output/jobs.db") -> None:
        self.db_path = Path(db_path)
        run_migrations(self.db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=20.0)
        conn.row_factory = sqlite3.Row
        return conn

    def upsert_application(
        self, job_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        status = str(payload.get("status") or "new").strip().lower()
        if status not in VALID_STATUSES:
            raise ValueError(
                f"Invalid application status '{status}'. Must be one of: {', '.join(VALID_STATUSES)}"
            )
        now_iso = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            job_exists = conn.execute(
                "SELECT id FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if not job_exists:
                raise KeyError(f"Job '{job_id}' not found")

            existing = conn.execute(
                "SELECT * FROM applications WHERE job_id = ?", (job_id,)
            ).fetchone()
            prev = dict(existing) if existing else {}

            applied_at = payload.get("applied_at", prev.get("applied_at"))
            if (
                status == "applied"
                and not applied_at
                and payload.get("confirm_applied", True)
            ):
                applied_at = now_iso[:10]

            notes = str(payload.get("notes", prev.get("notes", "")))
            recruiter_name = str(
                payload.get("recruiter_name", prev.get("recruiter_name", ""))
            )
            recruiter_contact = str(
                payload.get("recruiter_contact", prev.get("recruiter_contact", ""))
            )
            interview_date = payload.get("interview_date", prev.get("interview_date"))
            follow_up_date = payload.get("follow_up_date", prev.get("follow_up_date"))

            conn.execute(
                """
                INSERT INTO applications (
                    job_id, status, notes, applied_at, recruiter_name,
                    recruiter_contact, interview_date, follow_up_date, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status = excluded.status,
                    notes = excluded.notes,
                    applied_at = excluded.applied_at,
                    recruiter_name = excluded.recruiter_name,
                    recruiter_contact = excluded.recruiter_contact,
                    interview_date = excluded.interview_date,
                    follow_up_date = excluded.follow_up_date,
                    updated_at = excluded.updated_at
                """,
                (
                    job_id,
                    status,
                    notes,
                    applied_at,
                    recruiter_name,
                    recruiter_contact,
                    interview_date,
                    follow_up_date,
                    now_iso,
                ),
            )
            conn.commit()
            return self.get_application(job_id) or {}

    def get_application(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM applications WHERE job_id = ?", (job_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_applications(self, status: str | None = None) -> list[dict[str, Any]]:
        query = """
            SELECT j.id, j.site, j.title, j.company, j.location, j.work_mode,
                   j.job_url, j.job_url_direct, j.date_posted, j.relevance_score,
                   j.eligibility_status, j.availability_status, j.alternate_sources,
                   COALESCE(a.status, 'new') AS status,
                   COALESCE(a.notes, '') AS notes,
                   a.applied_at,
                   COALESCE(a.recruiter_name, '') AS recruiter_name,
                   COALESCE(a.recruiter_contact, '') AS recruiter_contact,
                   a.interview_date,
                   a.follow_up_date,
                   a.updated_at
            FROM applications a
            JOIN jobs j ON j.id = a.job_id
        """
        params: list[Any] = []
        if status and status != "all":
            query += " WHERE a.status = ?"
            params.append(status)
        else:
            query += " WHERE a.status != 'new'"
        query += " ORDER BY a.updated_at DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def get_stats(self) -> dict[str, int]:
        counts = {s: 0 for s in VALID_STATUSES}
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM applications GROUP BY status"
            ).fetchall()
            for r in rows:
                if r["status"] in counts:
                    counts[r["status"]] = int(r["cnt"])
            total_jobs = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        tracked = sum(v for k, v in counts.items() if k != "new")
        counts["new"] = max(0, int(total_jobs) - tracked)
        counts["total_tracked"] = tracked
        return counts
