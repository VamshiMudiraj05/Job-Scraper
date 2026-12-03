from __future__ import annotations

import gc
import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from migrations.schema_v2 import backup_database, run_migrations
from services.deduplication_service import (
    find_existing_duplicate,
    generate_vacancy_key,
)
from services.eligibility_service import assess_candidate_eligibility
from services.matching_service import disambiguate_aml_role, score_job
from services.profile_service import ProfileService
from services.validation_service import (
    normalize_job_record,
    normalize_text,
    normalize_url,
)

logger = logging.getLogger("jobspy.storage")

__all__ = [
    "JobDatabase",
    "calculate_relevance_score",
    "classify_fresher_eligibility",
    "disambiguate_aml_role",
    "generate_vacancy_key",
    "normalize_text",
    "normalize_url",
]


def classify_fresher_eligibility(
    title: str | None,
    description: str | None = None,
    experience_range: str | None = None,
    job_type: str | None = None,
    candidate_experience_years: float = 0.5,
) -> str:
    """Backward-compatible wrapper returning confirmed, likely, experienced, or unknown."""
    assessment = assess_candidate_eligibility(
        title=title,
        description=description,
        experience_range=experience_range,
        job_type=job_type,
        candidate_experience_years=candidate_experience_years,
    )
    return assessment.legacy_category


def calculate_relevance_score(
    job: dict[str, Any],
    profile: dict[str, Any] | None = None,
    preferences: dict[str, Any] | None = None,
    weights: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Deterministic 0-100 relevance scoring engine."""
    return score_job(
        job,
        profile=profile,
        preferences=preferences,
        weights=weights,
    )


class JobDatabase:
    """SQLite persistence layer for storing, updating, and deduplicating job records."""

    def __init__(self, db_path: str | Path = "jobs.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        run_migrations(self.db_path)

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=20.0)
        conn.row_factory = sqlite3.Row
        return conn

    def upsert_jobs(
        self,
        jobs_df: pd.DataFrame,
        min_score: int = 70,
        fresher_only: bool = False,
        entry_level_only: bool = False,
        profile: dict[str, Any] | None = None,
        preferences: dict[str, Any] | None = None,
        weights: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """
        Validate, score, deduplicate, and upsert jobs into SQLite.
        Preserves existing user application history, notes, and first_seen_at.
        """
        if jobs_df.empty:
            return {
                "total_processed": 0,
                "valid_extracted": 0,
                "new_jobs": 0,
                "duplicates_merged": 0,
                "updated_jobs": 0,
                "filtered_low_score": 0,
                "ineligible_excluded": 0,
            }

        if profile is None or preferences is None or weights is None:
            ps = ProfileService(self.db_path)
            if profile is None:
                profile = ps.get_profile()
            if preferences is None:
                preferences = ps.get_preferences()
            if weights is None:
                weights = preferences.get("scoring_weights")

        now_iso = datetime.now(timezone.utc).isoformat()
        records = jobs_df.to_dict("records")

        valid_count = 0
        new_count = 0
        updated_count = 0
        merged_count = 0
        filtered_count = 0
        ineligible_count = 0

        with self._get_connection() as conn:
            cursor = conn.cursor()

            for raw_rec in records:
                rec = normalize_job_record(raw_rec)
                if not rec["is_valid"]:
                    filtered_count += 1
                    continue
                valid_count += 1

                score_data = calculate_relevance_score(
                    rec,
                    profile=profile,
                    preferences=preferences,
                    weights=weights,
                )
                score = int(score_data["total_score"])

                if score_data["eligibility_status"] == "not_eligible":
                    ineligible_count += 1

                if score < min_score or score_data["is_rejected"]:
                    filtered_count += 1
                    continue

                if fresher_only and score_data["fresher_category"] not in (
                    "confirmed",
                    "likely",
                ):
                    filtered_count += 1
                    continue

                if entry_level_only and score_data["fresher_category"] == "experienced":
                    filtered_count += 1
                    continue

                rec["min_experience_years"] = score_data["min_experience_years"]
                rec["max_experience_years"] = score_data["max_experience_years"]

                dup = find_existing_duplicate(cursor, rec)
                breakdown_json = json.dumps(score_data)
                req_skills_json = json.dumps(rec["required_skills"])
                pref_skills_json = json.dumps(rec["preferred_skills"])
                skills_str = (
                    str(rec.get("skills"))
                    if rec.get("skills")
                    else (", ".join(rec["required_skills"]) or None)
                )

                if dup.matched_job_id and dup.match_type in (
                    "vacancy_key",
                    "requisition_id",
                ):
                    existing_row = cursor.execute(
                        "SELECT id, site, alternate_sources FROM jobs WHERE id = ?",
                        (dup.matched_job_id,),
                    ).fetchone()
                    if existing_row:
                        alt_sources = existing_row["alternate_sources"]
                        sources_list = json.loads(alt_sources) if alt_sources else []
                        already_has = any(
                            a.get("site") == rec["site"]
                            and a.get("job_url") == rec["job_url"]
                            for a in sources_list
                        )
                        if not already_has and rec["site"] != existing_row["site"]:
                            sources_list.append(
                                {
                                    "site": rec["site"],
                                    "job_id": rec.get("id") or rec["source_job_id"],
                                    "job_url": rec["job_url"],
                                    "discovered_at": now_iso,
                                    "confidence": dup.confidence,
                                }
                            )
                        cursor.execute(
                            """
                            UPDATE jobs SET
                                last_seen_at = ?,
                                alternate_sources = ?,
                                relevance_score = MAX(relevance_score, ?),
                                dedup_confidence = ?
                            WHERE id = ?
                            """,
                            (
                                now_iso,
                                json.dumps(sources_list),
                                score,
                                dup.confidence,
                                dup.matched_job_id,
                            ),
                        )
                        cursor.execute(
                            """
                            INSERT INTO job_sources (
                                job_id, site, source_job_id, job_url, job_url_direct,
                                requisition_id, raw_title, raw_location, raw_experience,
                                raw_date_posted, raw_payload, first_seen_at, last_seen_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(site, job_url) DO UPDATE SET
                                last_seen_at = excluded.last_seen_at,
                                job_url_direct = COALESCE(excluded.job_url_direct, job_sources.job_url_direct)
                            """,
                            (
                                dup.matched_job_id,
                                rec["site"],
                                rec["source_job_id"],
                                rec["job_url"],
                                rec.get("job_url_direct"),
                                rec.get("requisition_id"),
                                rec["title"],
                                rec.get("location"),
                                rec.get("experience_range"),
                                rec.get("date_posted"),
                                rec.get("raw_evidence"),
                                now_iso,
                                now_iso,
                            ),
                        )
                        merged_count += 1
                        continue

                if dup.matched_job_id:
                    cursor.execute(
                        """
                        UPDATE jobs SET
                            last_seen_at = ?,
                            job_url_direct = COALESCE(?, job_url_direct),
                            description = COALESCE(?, description),
                            skills = COALESCE(?, skills),
                            required_skills = COALESCE(?, required_skills),
                            preferred_skills = COALESCE(?, preferred_skills),
                            work_mode = CASE WHEN work_mode = 'unknown' THEN ? ELSE work_mode END,
                            min_experience_years = COALESCE(min_experience_years, ?),
                            max_experience_years = COALESCE(max_experience_years, ?),
                            employment_type = COALESCE(?, employment_type),
                            requisition_id = COALESCE(?, requisition_id),
                            fresher_category = ?,
                            eligibility_status = ?,
                            eligibility_explanation = ?,
                            relevance_score = ?,
                            score_breakdown = ?
                        WHERE id = ?
                        """,
                        (
                            now_iso,
                            rec.get("job_url_direct"),
                            rec.get("description"),
                            skills_str,
                            req_skills_json,
                            pref_skills_json,
                            rec["work_mode"],
                            score_data["min_experience_years"],
                            score_data["max_experience_years"],
                            rec["employment_type"],
                            rec.get("requisition_id"),
                            score_data["fresher_category"],
                            score_data["eligibility_status"],
                            score_data["eligibility_explanation"],
                            score,
                            breakdown_json,
                            dup.matched_job_id,
                        ),
                    )
                    cursor.execute(
                        """
                        INSERT INTO job_sources (
                            job_id, site, source_job_id, job_url, job_url_direct,
                            requisition_id, raw_title, raw_location, raw_experience,
                            raw_date_posted, raw_payload, first_seen_at, last_seen_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(site, job_url) DO UPDATE SET
                            last_seen_at = excluded.last_seen_at
                        """,
                        (
                            dup.matched_job_id,
                            rec["site"],
                            rec["source_job_id"],
                            rec["job_url"],
                            rec.get("job_url_direct"),
                            rec.get("requisition_id"),
                            rec["title"],
                            rec.get("location"),
                            rec.get("experience_range"),
                            rec.get("date_posted"),
                            rec.get("raw_evidence"),
                            now_iso,
                            now_iso,
                        ),
                    )
                    updated_count += 1
                else:
                    new_job_id = (
                        str(rec.get("id") or "")
                        or f"{rec['site']}-{abs(hash(rec['clean_url'] or rec['title']))}"
                    )
                    vac_key = generate_vacancy_key(
                        rec.get("company"), rec.get("title"), rec.get("location")
                    )
                    cursor.execute(
                        """
                        INSERT INTO jobs (
                            id, site, source_job_id, job_url, job_url_direct, clean_url,
                            title, norm_title, company, norm_company, location, work_mode,
                            date_posted, job_type, employment_type, salary_source, interval,
                            min_amount, max_amount, currency, is_remote, job_level,
                            job_function, listing_type, emails, description, company_industry,
                            company_url, company_logo, skills, required_skills, preferred_skills,
                            experience_range, min_experience_years, max_experience_years,
                            company_rating, company_reviews_count, requisition_id,
                            vacancy_key, alternate_sources, fresher_category,
                            eligibility_status, eligibility_explanation, availability_status,
                            relevance_score, score_breakdown, raw_evidence,
                            first_seen_at, last_seen_at
                        ) VALUES (
                            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                            ?, ?, ?, ?, ?
                        )
                        """,
                        (
                            new_job_id,
                            rec["site"],
                            rec["source_job_id"],
                            rec["job_url"],
                            rec.get("job_url_direct"),
                            rec["clean_url"],
                            rec["title"],
                            rec["norm_title"],
                            rec.get("company"),
                            rec["norm_company"],
                            rec.get("location"),
                            rec["work_mode"],
                            rec.get("date_posted"),
                            str(rec.get("job_type")) if rec.get("job_type") else None,
                            rec["employment_type"],
                            rec.get("salary_source"),
                            str(rec.get("interval")) if rec.get("interval") else None,
                            rec.get("min_amount"),
                            rec.get("max_amount"),
                            rec.get("currency"),
                            1
                            if rec.get("is_remote") or rec["work_mode"] == "remote"
                            else 0,
                            rec.get("job_level"),
                            rec.get("job_function"),
                            rec.get("listing_type"),
                            str(rec.get("emails")) if rec.get("emails") else None,
                            rec.get("description"),
                            rec.get("company_industry"),
                            rec.get("company_url"),
                            rec.get("company_logo"),
                            skills_str,
                            req_skills_json,
                            pref_skills_json,
                            rec.get("experience_range"),
                            score_data["min_experience_years"],
                            score_data["max_experience_years"],
                            rec.get("company_rating"),
                            rec.get("company_reviews_count"),
                            rec.get("requisition_id"),
                            vac_key,
                            json.dumps([]),
                            score_data["fresher_category"],
                            score_data["eligibility_status"],
                            score_data["eligibility_explanation"],
                            "unknown",
                            score,
                            breakdown_json,
                            rec.get("raw_evidence"),
                            now_iso,
                            now_iso,
                        ),
                    )
                    cursor.execute(
                        """
                        INSERT OR IGNORE INTO job_sources (
                            job_id, site, source_job_id, job_url, job_url_direct,
                            requisition_id, raw_title, raw_location, raw_experience,
                            raw_date_posted, raw_payload, first_seen_at, last_seen_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            new_job_id,
                            rec["site"],
                            rec["source_job_id"],
                            rec["job_url"],
                            rec.get("job_url_direct"),
                            rec.get("requisition_id"),
                            rec["title"],
                            rec.get("location"),
                            rec.get("experience_range"),
                            rec.get("date_posted"),
                            rec.get("raw_evidence"),
                            now_iso,
                            now_iso,
                        ),
                    )
                    new_count += 1

            conn.commit()

        return {
            "total_processed": len(records),
            "valid_extracted": valid_count,
            "new_jobs": new_count,
            "duplicates_merged": merged_count,
            "updated_jobs": updated_count,
            "filtered_low_score": filtered_count,
            "ineligible_excluded": ineligible_count,
        }

    def fetch_all(self, min_score: int = 70, site: str | None = None) -> pd.DataFrame:
        """Query stored jobs joined with user application tracking state."""
        query = """
            SELECT j.*,
                   COALESCE(a.status, 'new') AS application_status,
                   COALESCE(a.notes, '') AS application_notes,
                   a.applied_at,
                   COALESCE(a.recruiter_name, '') AS recruiter_name,
                   COALESCE(a.recruiter_contact, '') AS recruiter_contact,
                   a.interview_date,
                   a.follow_up_date
            FROM jobs j
            LEFT JOIN applications a ON a.job_id = j.id
            WHERE j.relevance_score >= ?
        """
        params: list[Any] = [min_score]
        if site:
            query += " AND j.site = ?"
            params.append(site)
        query += (
            " ORDER BY j.relevance_score DESC, j.date_posted DESC, j.last_seen_at DESC"
        )

        with self._get_connection() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def get_job_by_id(self, job_id: str) -> dict[str, Any] | None:
        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT j.*,
                       COALESCE(a.status, 'new') AS application_status,
                       COALESCE(a.notes, '') AS application_notes,
                       a.applied_at,
                       COALESCE(a.recruiter_name, '') AS recruiter_name,
                       COALESCE(a.recruiter_contact, '') AS recruiter_contact,
                       a.interview_date,
                       a.follow_up_date
                FROM jobs j
                LEFT JOIN applications a ON a.job_id = j.id
                WHERE j.id = ?
                """,
                (job_id,),
            ).fetchone()
            if not row:
                return None
            result = dict(row)
            sources = conn.execute(
                "SELECT site, source_job_id, job_url, job_url_direct, first_seen_at, last_seen_at FROM job_sources WHERE job_id = ?",
                (job_id,),
            ).fetchall()
            result["sources"] = [dict(s) for s in sources]
            return result

    def update_job_details(
        self,
        job_id: str,
        availability_status: str,
        last_verified_at: str,
        description: str | None = None,
    ) -> dict[str, Any] | None:
        with self._get_connection() as conn:
            conn.execute(
                """
                UPDATE jobs SET
                    availability_status = ?,
                    last_verified_at = ?,
                    description = COALESCE(?, description)
                WHERE id = ?
                """,
                (availability_status, last_verified_at, description, job_id),
            )
            conn.commit()
        return self.get_job_by_id(job_id)

    def count(self, min_score: int = 70) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM jobs WHERE relevance_score >= ?", (min_score,)
            )
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    def reset_database(self, mode: str = "jobs_only") -> dict[str, Any]:
        """
        Safely clear or delete the SQLite database after creating a backup copy.
        mode='jobs_only' preserves user_profiles and user_preferences.
        mode='full' deletes the database file and reinitializes a clean schema.
        """
        if mode not in ("jobs_only", "full"):
            raise ValueError("Invalid reset mode. Use 'jobs_only' or 'full'.")

        backup_path = backup_database(self.db_path)
        csv_path = self.db_path.parent / "jobs.csv"

        if mode == "jobs_only":
            with self._get_connection() as conn:
                conn.executescript(
                    """
                    DELETE FROM applications;
                    DELETE FROM job_sources;
                    DELETE FROM search_tasks;
                    DELETE FROM search_runs;
                    DELETE FROM platform_health_events;
                    DELETE FROM evaluation_runs;
                    DELETE FROM jobs;
                    """
                )
                conn.commit()
            if csv_path.exists():
                csv_path.unlink()
        else:
            gc.collect()
            deleted_file = False
            try:
                for suffix in ("", "-wal", "-shm"):
                    p = Path(f"{self.db_path}{suffix}")
                    if p.exists():
                        p.unlink()
                deleted_file = True
            except PermissionError:
                deleted_file = False

            if not deleted_file:
                conn = self._get_connection()
                try:
                    conn.executescript(
                        """
                        DELETE FROM applications;
                        DELETE FROM job_sources;
                        DELETE FROM search_tasks;
                        DELETE FROM search_runs;
                        DELETE FROM platform_health_events;
                        DELETE FROM evaluation_runs;
                        DELETE FROM jobs;
                        DELETE FROM user_profiles;
                        DELETE FROM user_preferences;
                        DELETE FROM schema_migrations;
                        """
                    )
                    conn.commit()
                    conn.execute("VACUUM")
                finally:
                    conn.close()

            if csv_path.exists():
                csv_path.unlink()
            run_migrations(self.db_path)

        return {
            "status": "reset",
            "mode": mode,
            "backup_path": str(backup_path) if backup_path else None,
            "remaining_jobs": self.count(min_score=0),
        }
