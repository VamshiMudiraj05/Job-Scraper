from datetime import date
from unittest.mock import MagicMock, patch

from jobspy.indeed import Indeed
from jobspy.indeed.constant import remote_key
from jobspy.model import ScraperInput
from jobspy.naukri import Naukri
from jobspy.util import parse_relative_date
from services.availability_service import verify_and_fetch_job_details


def test_parse_relative_date_handles_formats():
    ref = date(2026, 12, 2)
    assert parse_relative_date("Today", ref) == date(2026, 12, 2)
    assert parse_relative_date("Just now", ref) == date(2026, 12, 2)
    assert parse_relative_date("Yesterday", ref) == date(2026, 12, 1)
    assert parse_relative_date("2 days ago", ref) == date(2026, 11, 30)
    assert parse_relative_date("1 week ago", ref) == date(2026, 11, 25)
    assert parse_relative_date("2026-11-28", ref) == date(2026, 11, 28)
    assert parse_relative_date("not a date", ref) is None


def test_naukri_adapter_pagination_and_extraction():
    scraper = Naukri()
    scraper_input = ScraperInput(
        search_term="Java Developer", location="Hyderabad", results_wanted=2
    )
    page1 = MagicMock()
    page1.status_code = 200
    page1.json.return_value = {
        "noOfJobs": 2,
        "jobDetails": [
            {
                "jobId": "111222",
                "companyApplyJob": False,
                "title": "Java Developer",
                "companyName": "Acme India",
                "staticUrl": "acme-india-jobs",
                "jdURL": "/job-listings-java-dev-111222",
                "logoPathV3": None,
                "createdDate": 1764600000000,
                "employmentType": "Full Time",
                "placeholders": [
                    {"type": "location", "label": "Hybrid - Hyderabad"},
                    {"type": "salary", "label": "Not disclosed"},
                ],
                "salaryDetail": {
                    "hideSalary": True,
                    "minimumSalary": None,
                    "maximumSalary": None,
                    "currency": None,
                },
                "tagsAndSkills": "Java,Spring Boot,MySQL",
                "experienceText": "0-1 Yrs",
            }
        ],
    }
    page2 = MagicMock()
    page2.status_code = 200
    page2.json.return_value = {"noOfJobs": 2, "jobDetails": []}

    with patch.object(
        scraper, "_get_search_page_with_retry", side_effect=[page1, page2]
    ):
        jobs = scraper.scrape(scraper_input)
        assert len(jobs) == 1
        assert jobs[0].id == "nk-111222"
        assert jobs[0].experience_range == "0-1 Yrs"
        assert jobs[0].work_from_home_type == "Hybrid"
        assert scraper.telemetry.pages_retrieved >= 1


def test_naukri_406_sets_rate_limited_telemetry():
    scraper = Naukri()
    scraper.scraper_input = ScraperInput(search_term="Java Developer")
    mock_406 = MagicMock()
    mock_406.status_code = 406
    scraper.session = MagicMock()
    scraper.session.get.return_value = mock_406

    res = scraper._get_search_page_with_retry(
        {"keyword": "Java Developer"}, page=1, max_retries=1
    )
    assert res is None
    assert scraper.telemetry.status_category == "rate_limited"
    assert scraper.telemetry.rate_limited is True


def test_naukri_location_normalization_and_old_job_filtering():
    scraper = Naukri()
    scraper_input = ScraperInput(
        search_term="Software Engineer Intern",
        location="Hyderabad, Telangana, India",
        hours_old=24,
        results_wanted=5,
    )
    scraper.scraper_input = scraper_input
    params = scraper._search_params()
    assert params["location"] == "Hyderabad"
    assert params["jobAge"] == 1

    # Job with createdDate=0 and footerPlaceholderLabel="2 Weeks Ago" must be excluded under 24h
    page1 = MagicMock()
    page1.status_code = 200
    page1.json.return_value = {
        "noOfJobs": 1,
        "jobDetails": [
            {
                "jobId": "181126024011",
                "companyApplyJob": False,
                "title": "Internship Trainee",
                "companyName": "OldCorp",
                "staticUrl": "oldcorp",
                "jdURL": "/job-listings-oldcorp-181126024011",
                "logoPathV3": None,
                "createdDate": 0,
                "footerPlaceholderLabel": "2 Weeks Ago",
                "employmentType": "Full Time",
                "placeholders": [
                    {"type": "location", "label": "Hyderabad"},
                    {"type": "salary", "label": "Not disclosed"},
                ],
                "salaryDetail": {
                    "hideSalary": True,
                    "minimumSalary": None,
                    "maximumSalary": None,
                    "currency": None,
                },
            }
        ],
    }
    with patch.object(scraper, "_get_search_page_with_retry", return_value=page1):
        jobs = scraper.scrape(scraper_input)
        assert jobs == []


def test_indeed_adapter_extraction_and_error_distinction():
    scraper = Indeed()
    scraper_input = ScraperInput(
        search_term="Python Developer", location="Bengaluru", results_wanted=1
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "data": {
            "jobSearch": {
                "pageInfo": {"nextCursor": None},
                "results": [
                    {
                        "job": {
                            "key": "jk999",
                            "title": "Python Developer",
                            "sourceEmployerName": "DataWorks",
                            "dateOnIndeed": 1764600000000,
                            "description": {"html": "<p>Python and REST APIs</p>"},
                            "employer": {"name": "DataWorks"},
                            "location": {"city": "Bengaluru", "countryCode": "IN"},
                            "recruit": {"viewJobUrl": "https://company.example/apply"},
                            "attributes": [{"key": remote_key}],
                            "compensation": {
                                "baseSalary": None,
                                "currencyCode": None,
                                "estimated": None,
                            },
                        }
                    }
                ],
            }
        }
    }
    with patch.object(scraper, "_post_with_retry", return_value=mock_resp):
        jobs = scraper.scrape(scraper_input)
        assert len(jobs) == 1
        assert jobs[0].id == "in-jk999"
        assert jobs[0].is_remote is True
        assert jobs[0].work_from_home_type == "Remote"

    # Malformed GraphQL errors should mark extraction_failed
    bad_resp = MagicMock()
    bad_resp.status_code = 200
    bad_resp.json.return_value = {"errors": [{"message": "Schema changed"}]}
    scraper2 = Indeed()
    with patch.object(scraper2, "_post_with_retry", return_value=bad_resp):
        jobs2 = scraper2.scrape(scraper_input)
        assert jobs2 == []
        assert scraper2.telemetry.status_category == "extraction_failed"


def test_availability_verification_distinguishes_closed_vs_rate_limited():
    closed_resp = MagicMock()
    closed_resp.status_code = 200
    closed_resp.url = "https://www.linkedin.com/jobs/view/123"
    closed_resp.text = "<html><body><h1>Software Engineer</h1><p>No longer accepting applications</p></body></html>"

    with patch("services.availability_service.requests.get", return_value=closed_resp):
        res = verify_and_fetch_job_details(
            {"site": "linkedin", "job_url": "https://www.linkedin.com/jobs/view/123"}
        )
        assert res["availability_status"] == "closed"

    rate_resp = MagicMock()
    rate_resp.status_code = 429
    with patch("services.availability_service.requests.get", return_value=rate_resp):
        res2 = verify_and_fetch_job_details(
            {"site": "linkedin", "job_url": "https://www.linkedin.com/jobs/view/123"}
        )
        assert res2["availability_status"] == "verification_failed"
