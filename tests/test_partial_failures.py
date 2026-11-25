from unittest.mock import patch

from jobspy import scrape_jobs
from jobspy.model import JobPost, Location


def test_partial_source_failure_preserves_successful_results():
    """Verify that when one job board fails, successful results from other boards are retained."""
    mock_linkedin_job = JobPost(
        id="li-12345",
        site="linkedin",
        job_url="https://www.linkedin.com/jobs/view/12345",
        title="Backend Engineer",
        company="Infosys",
        location=Location(city="Hyderabad"),
    )

    def mock_scrape_linkedin(input_obj):
        return [mock_linkedin_job]

    def mock_scrape_naukri(input_obj):
        raise ConnectionError("Naukri server unreachable")

    with (
        patch("jobspy.linkedin.LinkedIn.scrape", side_effect=mock_scrape_linkedin),
        patch("jobspy.naukri.Naukri.scrape", side_effect=mock_scrape_naukri),
    ):
        df = scrape_jobs(
            site_name=["linkedin", "naukri"],
            search_term="Backend Engineer",
            location="Hyderabad",
        )

        assert not df.empty
        assert len(df) == 1
        assert df.iloc[0]["id"] == "li-12345"
        assert df.iloc[0]["title"] == "Backend Engineer"
