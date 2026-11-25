import pandas as pd

from jobspy.storage import (
    JobDatabase,
    generate_vacancy_key,
    normalize_text,
    normalize_url,
)


def test_normalize_url():
    raw_url = "https://www.linkedin.com/jobs/view/123456789?refId=abc&trackingId=xyz&utm_source=feed"
    expected = "https://www.linkedin.com/jobs/view/123456789"
    assert normalize_url(raw_url) == expected


def test_normalize_text():
    assert (
        normalize_text("  Software Engineer - Backend!  ")
        == "software engineer backend"
    )
    assert normalize_text("Google, Inc.") == "google inc"


def test_vacancy_key():
    key1 = generate_vacancy_key(
        "Infosys Limited", "Java Developer", "Hyderabad, Telangana, India"
    )
    key2 = generate_vacancy_key("infosys limited", "java developer", "Hyderabad")
    assert key1 == key2


def test_database_upsert_and_deduplication(tmp_path):
    db_file = tmp_path / "test_jobs.db"
    db = JobDatabase(db_file)

    initial_jobs = pd.DataFrame(
        [
            {
                "id": "li-101",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/101?refId=a",
                "title": "Software Engineer",
                "company": "TCS",
                "location": "Hyderabad, Telangana, India",
                "date_posted": "2026-10-28",
                "description": "Fresher batch 2024 welcome",
            },
            {
                "id": "in-201",
                "site": "indeed",
                "job_url": "https://in.indeed.com/viewjob?jk=201",
                "title": "Data Analyst",
                "company": "Wipro",
                "location": "Hyderabad, Telangana, India",
                "date_posted": "2026-10-27",
                "description": "Experience 2-4 years",
            },
        ]
    )

    stats1 = db.upsert_jobs(initial_jobs)
    assert stats1["new_jobs"] == 2
    assert db.count() == 2

    # Run again with same jobs plus a duplicate with different tracking param
    repeated_jobs = pd.DataFrame(
        [
            {
                "id": "li-101",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/101?refId=b&trackingId=999",
                "title": "Software Engineer",
                "company": "TCS",
                "location": "Hyderabad, Telangana, India",
                "date_posted": "2026-10-28",
                "description": "Fresher batch 2024 welcome",
            },
        ]
    )

    stats2 = db.upsert_jobs(repeated_jobs)
    assert stats2["new_jobs"] == 0
    assert stats2["updated_jobs"] == 1
    assert db.count() == 2  # No duplicate record created


def test_cross_portal_vacancy_linking(tmp_path):
    db_file = tmp_path / "test_cross.db"
    db = JobDatabase(db_file)

    job_linkedin = pd.DataFrame(
        [
            {
                "id": "li-501",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/501",
                "title": "React Developer",
                "company": "Accenture",
                "location": "Hyderabad, Telangana, India",
            }
        ]
    )
    db.upsert_jobs(job_linkedin)
    assert db.count() == 1

    # Same vacancy on Naukri
    job_naukri = pd.DataFrame(
        [
            {
                "id": "nk-801",
                "site": "naukri",
                "job_url": "https://www.naukri.com/job-listings-801",
                "title": "React Developer",
                "company": "Accenture",
                "location": "Hyderabad",
            }
        ]
    )
    stats = db.upsert_jobs(job_naukri)
    assert stats["duplicates_merged"] == 1
    assert db.count() == 1  # Linked to existing vacancy record!
