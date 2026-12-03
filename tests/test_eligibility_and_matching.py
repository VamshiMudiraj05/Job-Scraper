from services.eligibility_service import assess_candidate_eligibility
from services.matching_service import score_job
from services.validation_service import canonicalize_title


def test_experience_expressions_and_eligibility_classification():
    assert (
        assess_candidate_eligibility(
            "Software Engineer", description="Freshers can apply. Java and SQL."
        ).status
        == "eligible"
    )
    assert (
        assess_candidate_eligibility(
            "Java Developer", description="No prior experience required."
        ).status
        == "eligible"
    )
    assert (
        assess_candidate_eligibility(
            "Backend Developer", experience_range="0-1 year"
        ).status
        == "eligible"
    )
    assert (
        assess_candidate_eligibility(
            "Frontend Developer", description="Up to 2 years experience in React.js"
        ).status
        == "eligible"
    )
    assert (
        assess_candidate_eligibility(
            "AI Engineer", description="Minimum 1 year experience in Python"
        ).status
        == "likely_eligible"
    )
    assert (
        assess_candidate_eligibility(
            "Java Developer", description="At least 3 years of experience required"
        ).status
        == "not_eligible"
    )
    assert (
        assess_candidate_eligibility(
            "Python Developer",
            description="2+ years of professional experience required",
        ).status
        == "not_eligible"
    )
    assert (
        assess_candidate_eligibility(
            "Software Developer",
            description="2+ years experience preferred but not mandatory.",
        ).status
        == "likely_eligible"
    )
    assert assess_candidate_eligibility("Python Developer").status == "needs_review"


def test_senior_titles_excluded_even_with_matching_skills():
    for senior_title in (
        "Senior Software Engineer",
        "Lead Developer",
        "Principal Engineer",
        "Staff Engineer",
        "Engineering Manager",
        "Software Architect",
    ):
        scored = score_job(
            {
                "title": senior_title,
                "company": "BigTech",
                "location": "Hyderabad, Telangana, India",
                "description": "Java, Spring Boot, Python, React.js, MySQL, Git",
            }
        )
        assert scored["eligibility_status"] == "not_eligible"
        assert scored["is_rejected"] is True
        assert scored["passed_threshold"] is False


def test_title_normalization_and_false_positives():
    assert canonicalize_title("SDE I") == canonicalize_title(
        "Software Development Engineer I"
    )
    assert canonicalize_title("Java Backend Developer") == canonicalize_title(
        "Backend Java Developer"
    )

    for fp in ("Sales Engineer", "Civil Engineer", "AML Compliance Analyst"):
        res = score_job(
            {"title": fp, "location": "Hyderabad", "description": "Non-software"}
        )
        assert res["is_rejected"] is True
        assert res["total_score"] == 0


def test_explainable_matching_breakdown_and_skills():
    res = score_job(
        {
            "title": "Associate Software Engineer",
            "company": "CloudIndia",
            "location": "Hyderabad, Telangana, India",
            "description": "Freshers can apply. Skills: Java, Spring Boot, REST APIs, MySQL, Git, Docker.",
            "date_posted": "Today",
        }
    )
    assert res["passed_threshold"] is True
    assert "Java" in res["matching_skills"]
    assert "Spring Boot" in res["matching_skills"]
    assert "Docker" in res["missing_required_skills"]
    assert res["eligibility_explanation"]
    assert len(res["reasons"]) >= 3
