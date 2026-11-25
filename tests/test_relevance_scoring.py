import pandas as pd

from jobspy.storage import (
    JobDatabase,
    calculate_relevance_score,
    disambiguate_aml_role,
)


def test_aml_disambiguation():
    """Verify AML Engineer disambiguates Anti-Money Laundering vs Applied Machine Learning."""
    # Financial compliance case -> Rejected
    aml_finance_title = "AML Compliance Analyst"
    aml_finance_desc = "Review suspicious transaction monitoring, perform KYC due diligence, and comply with BSA regulations."
    allowed, msg = disambiguate_aml_role(aml_finance_title, aml_finance_desc)
    assert allowed is False
    assert "Anti-Money Laundering" in msg

    # Applied Machine Learning case -> Accepted
    aml_tech_title = "AML Engineer"
    aml_tech_desc = "Design applied machine learning algorithms using PyTorch and Python for deep learning model training."
    allowed2, msg2 = disambiguate_aml_role(aml_tech_title, aml_tech_desc)
    assert allowed2 is True
    assert "Applied Machine Learning" in msg2


def test_non_technical_roles_rejected():
    """Verify non-technical roles are rejected even if they contain words like 'Executive' or 'Associate'."""
    excluded_samples = [
        {
            "title": "Sales Development Representative",
            "company": "SaaS Corp",
            "location": "Hyderabad",
        },
        {
            "title": "Customer Support Associate",
            "company": "BPO Global",
            "location": "Hyderabad",
        },
        {"title": "HR Recruiter", "company": "Tech Staffing", "location": "Hyderabad"},
        {
            "title": "Back Office Data Entry Operator",
            "company": "Logistics Ltd",
            "location": "Hyderabad",
        },
        {
            "title": "Hardware & Network Technician",
            "company": "IT Solutions",
            "location": "Hyderabad",
        },
        {
            "title": "Accountant / Bookkeeper",
            "company": "FinCorp",
            "location": "Hyderabad",
        },
    ]

    for job in excluded_samples:
        score_data = calculate_relevance_score(job)
        assert score_data["is_rejected"] is True
        assert score_data["total_score"] == 0
        assert score_data["passed_threshold"] is False


def test_high_relevance_entry_level_roles():
    """Verify target software, data, and AI roles achieve score >= 70."""
    valid_jobs = [
        {
            "title": "Associate Software Engineer",
            "company": "Infosys",
            "location": "Hyderabad, Telangana, India",
            "description": "Looking for freshers batch 2024 with core Java, Spring Boot, and SQL skills.",
            "date_posted": "2026-10-28",
        },
        {
            "title": "Junior Python Developer",
            "company": "TCS",
            "location": "Hyderabad, Telangana, India",
            "description": "Entry-level Python developer with experience in Django, REST APIs, and Git.",
            "date_posted": "2026-10-27",
        },
        {
            "title": "Data Analyst Intern",
            "company": "Swiggy",
            "location": "Bengaluru, Karnataka, India",
            "description": "Internship for data enthusiasts skilled in Python, Pandas, and SQL.",
            "date_posted": "2026-10-29",
        },
        {
            "title": "Associate AI Engineer",
            "company": "AiTech Labs",
            "location": "Hyderabad, Telangana, India",
            "description": "Hands-on role developing LLM applications and Generative AI pipelines using Python and PyTorch.",
            "date_posted": "2026-10-29",
        },
        {
            "title": "AML Engineer",
            "company": "DeepTech",
            "location": "Remote, India",
            "is_remote": True,
            "description": "Applied Machine Learning engineer to build PyTorch neural networks and algorithms.",
            "date_posted": "2026-10-29",
        },
    ]

    for job in valid_jobs:
        score_data = calculate_relevance_score(job)
        assert score_data["is_rejected"] is False
        assert score_data["total_score"] >= 70
        assert score_data["passed_threshold"] is True


def test_senior_roles_penalized():
    """Verify senior/lead roles do not score high enough to crowd out entry-level opportunities."""
    senior_job = {
        "title": "Senior Principal Architect - Java",
        "company": "Oracle",
        "location": "Hyderabad, Telangana, India",
        "description": "10+ years of enterprise architecture experience required.",
        "date_posted": "2026-10-29",
    }
    score_data = calculate_relevance_score(senior_job)
    # Experience score for senior must be 0
    assert score_data["experience_score"] == 0
    assert (
        score_data["total_score"] < 70
        or score_data["fresher_category"] == "experienced"
    )


def test_database_upsert_enforces_relevance_threshold(tmp_path):
    """Verify JobDatabase filters out jobs scoring < 70."""
    db_file = tmp_path / "filtered_jobs.db"
    db = JobDatabase(db_file)

    batch = pd.DataFrame(
        [
            # High scoring software role (should pass)
            {
                "id": "li-valid-1",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/1001",
                "title": "Associate Software Engineer",
                "company": "Wipro",
                "location": "Hyderabad, Telangana, India",
                "description": "Fresher role Java, Python, SQL",
                "date_posted": "2026-10-29",
            },
            # Non-tech sales role (must be rejected)
            {
                "id": "li-invalid-2",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/1002",
                "title": "Business Development Executive (Sales)",
                "company": "SalesHub",
                "location": "Hyderabad, Telangana, India",
                "description": "Cold calling and lead generation",
                "date_posted": "2026-10-29",
            },
        ]
    )

    stats = db.upsert_jobs(batch, min_score=70)
    assert stats["new_jobs"] == 1
    assert stats["filtered_low_score"] == 1

    stored = db.fetch_all(min_score=70)
    assert len(stored) == 1
    assert stored.iloc[0]["id"] == "li-valid-1"
    assert stored.iloc[0]["relevance_score"] >= 70
