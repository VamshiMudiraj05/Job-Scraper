from unittest.mock import MagicMock, patch

from jobspy.linkedin import LinkedIn
from jobspy.model import JobType, ScraperInput


def test_linkedin_search_params():
    """Verify that LinkedIn search params include remote and job type filters."""
    scraper = LinkedIn()
    scraper.scraper_input = ScraperInput(
        search_term="Python Developer",
        location="Hyderabad, Telangana, India",
        is_remote=True,
        job_type=JobType.FULL_TIME,
        hours_old=24,
    )
    params = scraper._search_params()
    assert params["keywords"] == "Python Developer"
    assert "Hyderabad" in params["location"]
    assert params["f_WT"] == "2"  # Remote filter
    assert params["f_JT"] == "F"  # Full-time filter
    assert params["f_TPR"] == "r86400"  # 24 hours * 3600


SAMPLE_HTML_PAGE = """
<html>
<body>
  <ul class="jobs-search__results-list">
    <li>
      <div class="base-search-card" data-entity-urn="urn:li:jobPosting:9990001">
        <h3 class="base-search-card__title">Software Engineer</h3>
        <h4 class="base-search-card__subtitle">
          <a href="https://in.linkedin.com/company/tech-corp?trk=public">Tech Corp</a>
        </h4>
        <span class="job-search-card__location">Hyderabad, Telangana, India</span>
        <time datetime="2026-10-28"></time>
        <a class="base-card__full-link" href="https://in.linkedin.com/jobs/view/9990001?trackingId=xyz"></a>
      </div>
    </li>
  </ul>
</body>
</html>
"""

EMPTY_HTML_PAGE = "<!DOCTYPE html>\n\n<!---->"


def test_linkedin_scrape_mock_success():
    """Test successful scraping and parsing with mocked HTML response."""
    scraper = LinkedIn()
    scraper_input = ScraperInput(
        search_term="Software Engineer",
        location="Hyderabad",
        results_wanted=1,
    )

    mock_resp1 = MagicMock()
    mock_resp1.status_code = 200
    mock_resp1.text = SAMPLE_HTML_PAGE

    mock_resp2 = MagicMock()
    mock_resp2.status_code = 200
    mock_resp2.text = EMPTY_HTML_PAGE

    with patch.object(
        scraper, "_get_search_page_with_retry", side_effect=[mock_resp1, mock_resp2]
    ):
        jobs = scraper.scrape(scraper_input)
        assert len(jobs) == 1
        job = jobs[0]
        assert job.id == "li-9990001"
        assert job.title == "Software Engineer"
        assert job.company == "Tech Corp"
        assert "Hyderabad" in str(job.location)


def test_linkedin_pagination_stops_safely_on_empty():
    """Verify pagination stops when an empty page is returned, without infinite loop."""
    scraper = LinkedIn()
    scraper_input = ScraperInput(results_wanted=50)

    mock_empty = MagicMock()
    mock_empty.status_code = 200
    mock_empty.text = EMPTY_HTML_PAGE

    with patch.object(scraper, "_get_search_page_with_retry", return_value=mock_empty):
        jobs = scraper.scrape(scraper_input)
        assert len(jobs) == 0


def test_linkedin_rate_limit_handled_gracefully():
    """Verify HTTP 429 rate limit is handled gracefully and returns collected partial results."""
    scraper = LinkedIn()
    scraper_input = ScraperInput(results_wanted=10)

    mock_page1 = MagicMock()
    mock_page1.status_code = 200
    mock_page1.text = SAMPLE_HTML_PAGE

    # Next page returns None (rate limited after retries)
    with patch.object(
        scraper, "_get_search_page_with_retry", side_effect=[mock_page1, None]
    ):
        jobs = scraper.scrape(scraper_input)
        assert len(jobs) == 1  # Retains results collected prior to rate limit


def test_linkedin_missing_fields_no_crash():
    """Verify job card missing company/location tags does not crash the scraper."""
    card_html = """
    <div class="base-search-card" data-entity-urn="urn:li:jobPosting:8880002">
      <h3 class="base-search-card__title">Python Developer</h3>
    </div>
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(card_html, "html.parser")
    job_card = soup.find(class_="base-search-card")

    scraper = LinkedIn()
    scraper.scraper_input = ScraperInput(location="Hyderabad")
    job = scraper._process_job(job_card, "8880002")
    assert job.id == "li-8880002"
    assert job.title == "Python Developer"
    assert job.company is None
    assert "Hyderabad" in str(job.location)
