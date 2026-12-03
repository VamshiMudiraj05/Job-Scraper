from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from services.config_service import (
    get_default_preferences,
    get_default_profile,
    get_default_schedule,
    get_default_weights,
)

CURRENT_SCHEMA_VERSION = 2

JOBS_EXTRA_COLUMNS: list[tuple[str, str]] = [
    ("source_job_id", "TEXT"),
    ("work_mode", "TEXT DEFAULT 'unknown'"),
    ("min_experience_years", "REAL"),
    ("max_experience_years", "REAL"),
    ("employment_type", "TEXT"),
    ("required_skills", "TEXT"),
    ("preferred_skills", "TEXT"),
    ("company_career_url", "TEXT"),
    ("requisition_id", "TEXT"),
    ("eligibility_status", "TEXT DEFAULT 'needs_review'"),
    ("eligibility_explanation", "TEXT"),
    ("availability_status", "TEXT DEFAULT 'unknown'"),
    ("last_verified_at", "TEXT"),
    ("raw_evidence", "TEXT"),
    ("dedup_confidence", "REAL DEFAULT 1.0"),
]


def backup_database(db_path: Path) -> Path | None:
    """Create a timestamped backup before applying schema migrations."""
    if not db_path.exists() or db_path.stat().st_size == 0:
        return None
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_path = backup_dir / f"{db_path.stem}_pre_migration_{stamp}.db"
    if not backup_path.exists():
        shutil.copy2(db_path, backup_path)
    return backup_path


def _infer_source_job_id(job_id: str, site: str) -> str:
    for prefix in ("li-", "nk-", "in-"):
        if job_id.startswith(prefix):
            return job_id[len(prefix) :]
    return job_id


def _map_legacy_fresher(fresher_cat: str | None) -> str:
    mapping = {
        "confirmed": "eligible",
        "likely": "likely_eligible",
        "unknown": "needs_review",
        "experienced": "not_eligible",
    }
    return mapping.get((fresher_cat or "").lower(), "needs_review")


def run_migrations(db_path: str | Path) -> int:
    """Ensure SQLite database is migrated safely to CURRENT_SCHEMA_VERSION."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )

        # Ensure baseline jobs table exists for brand new DBs
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                site TEXT NOT NULL,
                job_url TEXT NOT NULL,
                job_url_direct TEXT,
                clean_url TEXT,
                title TEXT NOT NULL,
                norm_title TEXT,
                company TEXT,
                norm_company TEXT,
                location TEXT,
                date_posted TEXT,
                job_type TEXT,
                salary_source TEXT,
                interval TEXT,
                min_amount REAL,
                max_amount REAL,
                currency TEXT,
                is_remote INTEGER,
                job_level TEXT,
                job_function TEXT,
                listing_type TEXT,
                emails TEXT,
                description TEXT,
                company_industry TEXT,
                company_url TEXT,
                company_logo TEXT,
                skills TEXT,
                experience_range TEXT,
                company_rating REAL,
                company_reviews_count INTEGER,
                vacancy_key TEXT,
                alternate_sources TEXT,
                fresher_category TEXT,
                relevance_score INTEGER DEFAULT 0,
                score_breakdown TEXT,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            );
            """
        )

        applied = {
            row["version"]
            for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        if CURRENT_SCHEMA_VERSION in applied:
            return CURRENT_SCHEMA_VERSION

        # Backup existing DB before altering schema
        has_rows = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] > 0
        if has_rows:
            conn.commit()
            backup_database(path)

        now_iso = datetime.now(timezone.utc).isoformat()
        if 1 not in applied:
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (1, "baseline_jobs_table", now_iso),
            )

        # Apply v2 columns to jobs table
        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()
        }
        for col_name, col_def in JOBS_EXTRA_COLUMNS:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {col_name} {col_def}")

        # Create v2 tables
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS job_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL,
                site TEXT NOT NULL,
                source_job_id TEXT,
                job_url TEXT NOT NULL,
                job_url_direct TEXT,
                requisition_id TEXT,
                raw_title TEXT,
                raw_location TEXT,
                raw_experience TEXT,
                raw_date_posted TEXT,
                raw_payload TEXT,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                UNIQUE(site, job_url)
            );

            CREATE TABLE IF NOT EXISTS user_profiles (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT DEFAULT '',
                email TEXT DEFAULT '',
                experience_years REAL DEFAULT 0.5,
                experience_label TEXT DEFAULT 'Fresher / 0-1 year',
                graduation_year INTEGER,
                skills_json TEXT NOT NULL,
                resume_filename TEXT,
                resume_parsed_json TEXT,
                resume_updated_at TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_preferences (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                target_roles_json TEXT NOT NULL,
                preferred_categories_json TEXT NOT NULL,
                preferred_locations_json TEXT NOT NULL,
                remote_preference TEXT DEFAULT 'include_remote',
                employment_types_json TEXT NOT NULL,
                expected_salary TEXT DEFAULT '',
                min_matching_score INTEGER DEFAULT 70,
                default_freshness_hours INTEGER DEFAULT 24,
                enabled_platforms_json TEXT NOT NULL,
                excluded_companies_json TEXT NOT NULL,
                excluded_titles_json TEXT NOT NULL,
                excluded_keywords_json TEXT NOT NULL,
                scoring_weights_json TEXT NOT NULL,
                ai_config_json TEXT NOT NULL,
                schedule_config_json TEXT NOT NULL,
                custom_categories_json TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS search_runs (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                trigger_type TEXT NOT NULL,
                selected_platforms_json TEXT NOT NULL,
                selected_categories_json TEXT NOT NULL,
                selected_roles_json TEXT NOT NULL,
                filters_json TEXT NOT NULL,
                total_tasks INTEGER DEFAULT 0,
                completed_tasks INTEGER DEFAULT 0,
                failed_tasks INTEGER DEFAULT 0,
                current_platform TEXT,
                current_role TEXT,
                pages_retrieved INTEGER DEFAULT 0,
                raw_jobs_discovered INTEGER DEFAULT 0,
                valid_jobs_extracted INTEGER DEFAULT 0,
                duplicates_detected INTEGER DEFAULT 0,
                ineligible_excluded INTEGER DEFAULT 0,
                relevant_jobs_found INTEGER DEFAULT 0,
                errors_json TEXT DEFAULT '{}',
                warnings_json TEXT DEFAULT '[]',
                started_at TEXT NOT NULL,
                finished_at TEXT,
                elapsed_seconds REAL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS search_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                platform TEXT NOT NULL,
                role TEXT NOT NULL,
                location TEXT NOT NULL,
                status TEXT NOT NULL,
                pages_retrieved INTEGER DEFAULT 0,
                raw_count INTEGER DEFAULT 0,
                valid_count INTEGER DEFAULT 0,
                duplicate_count INTEGER DEFAULT 0,
                ineligible_count INTEGER DEFAULT 0,
                relevant_count INTEGER DEFAULT 0,
                error_category TEXT,
                error_message TEXT,
                duration_seconds REAL DEFAULT 0.0,
                started_at TEXT,
                finished_at TEXT
            );

            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'new',
                notes TEXT DEFAULT '',
                applied_at TEXT,
                recruiter_name TEXT DEFAULT '',
                recruiter_contact TEXT DEFAULT '',
                interview_date TEXT,
                follow_up_date TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS platform_health_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                run_id TEXT,
                status TEXT NOT NULL,
                jobs_extracted INTEGER DEFAULT 0,
                duration_seconds REAL DEFAULT 0.0,
                missing_url_count INTEGER DEFAULT 0,
                missing_company_count INTEGER DEFAULT 0,
                missing_location_count INTEGER DEFAULT 0,
                missing_description_count INTEGER DEFAULT 0,
                missing_date_count INTEGER DEFAULT 0,
                error_message TEXT,
                recorded_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS evaluation_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                benchmark_name TEXT NOT NULL,
                platform TEXT NOT NULL,
                sample_size INTEGER DEFAULT 0,
                metrics_json TEXT NOT NULL,
                report_markdown TEXT,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_clean_url ON jobs(clean_url);
            CREATE INDEX IF NOT EXISTS idx_vacancy_key ON jobs(vacancy_key);
            CREATE INDEX IF NOT EXISTS idx_site ON jobs(site);
            CREATE INDEX IF NOT EXISTS idx_date_posted ON jobs(date_posted);
            CREATE INDEX IF NOT EXISTS idx_relevance_score ON jobs(relevance_score);
            CREATE INDEX IF NOT EXISTS idx_jobs_source_job_id ON jobs(source_job_id);
            CREATE INDEX IF NOT EXISTS idx_jobs_norm_company ON jobs(norm_company);
            CREATE INDEX IF NOT EXISTS idx_jobs_norm_title ON jobs(norm_title);
            CREATE INDEX IF NOT EXISTS idx_jobs_eligibility ON jobs(eligibility_status);
            CREATE INDEX IF NOT EXISTS idx_job_sources_job_id ON job_sources(job_id);
            CREATE INDEX IF NOT EXISTS idx_job_sources_site_sid ON job_sources(site, source_job_id);
            CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);
            CREATE INDEX IF NOT EXISTS idx_search_tasks_run_id ON search_tasks(run_id);
            CREATE INDEX IF NOT EXISTS idx_health_platform_time ON platform_health_events(platform, recorded_at);
            """
        )

        # Backfill existing jobs metadata safely
        rows = conn.execute("SELECT * FROM jobs").fetchall()
        for raw_row in rows:
            row = dict(raw_row)
            sid = row.get("source_job_id") or _infer_source_job_id(
                row["id"], row["site"]
            )
            elig = row.get("eligibility_status")
            if not elig or elig == "needs_review":
                elig = _map_legacy_fresher(row.get("fresher_category"))
            wfh = row.get("work_from_home_type")
            if row.get("is_remote"):
                work_mode = "remote"
            elif wfh and "hybrid" in str(wfh).lower():
                work_mode = "hybrid"
            elif wfh and "office" in str(wfh).lower():
                work_mode = "onsite"
            else:
                work_mode = "unknown"

            conn.execute(
                """
                UPDATE jobs SET
                    source_job_id = COALESCE(source_job_id, ?),
                    eligibility_status = ?,
                    work_mode = ?
                WHERE id = ?
                """,
                (sid, elig, work_mode, row["id"]),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO job_sources (
                    job_id, site, source_job_id, job_url, job_url_direct,
                    raw_title, raw_location, raw_experience, raw_date_posted,
                    first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row["site"],
                    sid,
                    row["job_url"],
                    row.get("job_url_direct"),
                    row["title"],
                    row.get("location"),
                    row.get("experience_range"),
                    row.get("date_posted"),
                    row["first_seen_at"],
                    row["last_seen_at"],
                ),
            )
            if row.get("alternate_sources"):
                try:
                    alts = json.loads(row["alternate_sources"])
                    for alt in alts:
                        alt_site = alt.get("site") or row["site"]
                        alt_url = alt.get("job_url")
                        alt_jid = alt.get("job_id") or ""
                        if alt_url:
                            conn.execute(
                                """
                                INSERT OR IGNORE INTO job_sources (
                                    job_id, site, source_job_id, job_url,
                                    raw_title, raw_location, first_seen_at, last_seen_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    row["id"],
                                    alt_site,
                                    _infer_source_job_id(str(alt_jid), str(alt_site)),
                                    alt_url,
                                    row["title"],
                                    row.get("location"),
                                    alt.get("discovered_at") or row["first_seen_at"],
                                    alt.get("discovered_at") or row["last_seen_at"],
                                ),
                            )
                except Exception:
                    pass

        # Seed default user profile & preferences if missing
        profile = get_default_profile()
        conn.execute(
            """
            INSERT OR IGNORE INTO user_profiles (
                id, name, email, experience_years, experience_label,
                graduation_year, skills_json, updated_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile["name"],
                profile["email"],
                float(profile["experience_years"]),
                profile["experience_label"],
                int(profile["graduation_year"])
                if profile.get("graduation_year")
                else None,
                json.dumps(profile["skills"]),
                now_iso,
            ),
        )

        prefs = get_default_preferences()
        weights = get_default_weights()
        sched = get_default_schedule()
        conn.execute(
            """
            INSERT OR IGNORE INTO user_preferences (
                id, target_roles_json, preferred_categories_json,
                preferred_locations_json, remote_preference, employment_types_json,
                expected_salary, min_matching_score, default_freshness_hours,
                enabled_platforms_json, excluded_companies_json,
                excluded_titles_json, excluded_keywords_json,
                scoring_weights_json, ai_config_json, schedule_config_json,
                custom_categories_json, updated_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
            """,
            (
                json.dumps(prefs["target_roles"]),
                json.dumps(prefs["preferred_categories"]),
                json.dumps(prefs["preferred_locations"]),
                prefs["remote_preference"],
                json.dumps(prefs["employment_types"]),
                prefs["expected_salary"],
                int(prefs["min_matching_score"]),
                int(prefs["default_freshness_hours"]),
                json.dumps(prefs["enabled_platforms"]),
                json.dumps(prefs["excluded_companies"]),
                json.dumps(prefs["excluded_titles"]),
                json.dumps(prefs["excluded_keywords"]),
                json.dumps(weights),
                json.dumps(
                    {
                        "enabled": False,
                        "provider": "none",
                        "send_resume_externally": False,
                    }
                ),
                json.dumps(sched),
                now_iso,
            ),
        )

        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (2, "upgrade_v2_tables_and_indexes", now_iso),
        )
        conn.commit()
        return CURRENT_SCHEMA_VERSION
    finally:
        conn.close()
