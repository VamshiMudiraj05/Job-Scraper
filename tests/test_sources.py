import pytest

from jobspy import SCRAPER_MAPPING, scrape_jobs
from jobspy.model import Site


def test_supported_sites_enum():
    """Verify that only LinkedIn, Naukri, and Indeed are present in Site enum."""
    supported = {site.value for site in Site}
    assert supported == {"linkedin", "naukri", "indeed"}


def test_scraper_mapping_keys():
    """Verify that SCRAPER_MAPPING only maps the 3 allowed sources."""
    assert set(SCRAPER_MAPPING.keys()) == {Site.LINKEDIN, Site.NAUKRI, Site.INDEED}


def test_removed_portals_rejected_with_clear_message():
    """Verify that querying removed portals raises an explicit, informative error."""
    removed = ["glassdoor", "zip_recruiter", "bayt", "bdjobs", "hellowork", "google"]
    for site_str in removed:
        with pytest.raises(ValueError) as excinfo:
            Site(site_str)
        assert "removed" in str(excinfo.value).lower()
        assert "supported sites" in str(excinfo.value).lower()


def test_scrape_jobs_rejects_removed_site():
    """Verify scrape_jobs raises ValueError when an invalid or removed site is requested."""
    with pytest.raises(ValueError) as excinfo:
        scrape_jobs(site_name=["glassdoor"])
    assert "Invalid site_name" in str(excinfo.value)
