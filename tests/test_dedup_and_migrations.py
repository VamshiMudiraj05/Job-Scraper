import sqlite3

import pandas as pd

from jobspy.storage import JobDatabase
from migrations.schema_v2 import run_migrations
from services.application_service import ApplicationService


def test_migration_preserves_existing_records_and_creates_backup(tmp_path):
    db_file = tmp_path / "legacy.db"
    # Create a v1-style table with existing rows
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """
        CREATE TABLE jobs (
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
        )
        """
    )
    conn.execute(
        """
        INSERT INTO jobs (
            id, site, job_url, title, company, location, fresher_category,
            relevance_score, first_seen_at, last_seen_at
        ) VALUES (
            'li-legacy-1', 'linkedin', 'https://www.linkedin.com/jobs/view/1',
            'Software Engineer', 'LegacyCorp', 'Hyderabad', 'confirmed',
            85, '2026-10-01T00:00:00Z', '2026-10-01T00:00:00Z'
        )
        """
    )
    conn.commit()
    conn.close()

    version = run_migrations(db_file)
    assert version == 2
    assert list((tmp_path / "backups").glob("legacy_pre_migration_*.db"))

    db = JobDatabase(db_file)
    assert db.count(min_score=0) == 1
    job = db.get_job_by_id("li-legacy-1")
    assert job is not None
    assert job["eligibility_status"] == "eligible"
    assert len(job["sources"]) == 1


def test_application_history_preserved_across_rediscovery(tmp_path):
    db_file = tmp_path / "app_preserve.db"
    db = JobDatabase(db_file)
    apps = ApplicationService(db_file)

    df = pd.DataFrame(
        [
            {
                "id": "li-701",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/701",
                "title": "Java Developer",
                "company": "Infosys",
                "location": "Hyderabad, Telangana, India",
                "description": "Freshers can apply. Java, Spring Boot, MySQL.",
            }
        ]
    )
    db.upsert_jobs(df, min_score=70)
    apps.upsert_application(
        "li-701",
        {
            "status": "interview",
            "notes": "Round 1 scheduled",
            "interview_date": "2026-12-10",
        },
    )

    # Re-scrape same job
    db.upsert_jobs(df, min_score=70)
    fetched = db.get_job_by_id("li-701")
    assert fetched is not None
    assert fetched["application_status"] == "interview"
    assert fetched["application_notes"] == "Round 1 scheduled"
    assert fetched["interview_date"] == "2026-12-10"


def test_distinct_requisition_ids_not_falsely_merged(tmp_path):
    db_file = tmp_path / "req_dedup.db"
    db = JobDatabase(db_file)

    df = pd.DataFrame(
        [
            {
                "id": "li-801",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/801",
                "title": "Software Engineer",
                "company": "TechGiant",
                "location": "Hyderabad, Telangana, India",
                "description": "Requisition ID: REQ-1001. Java Spring Boot freshers.",
            },
            {
                "id": "nk-802",
                "site": "naukri",
                "job_url": "https://www.naukri.com/job-listings-802",
                "title": "Software Engineer",
                "company": "TechGiant",
                "location": "Hyderabad, Telangana, India",
                "description": "Requisition ID: REQ-9999. Python React freshers.",
            },
        ]
    )
    stats = db.upsert_jobs(df, min_score=70)
    assert stats["new_jobs"] == 2
    assert stats["duplicates_merged"] == 0
