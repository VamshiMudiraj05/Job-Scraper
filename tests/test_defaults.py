from jobspy.discovery import JobDiscoveryConfig
from jobspy.model import Country, ScraperInput, Site


def test_scraper_input_defaults():
    """Verify ScraperInput defaults to India, Hyderabad, and the 3 supported sites."""
    inp = ScraperInput()
    assert inp.country_indeed == Country.INDIA
    assert "Hyderabad" in inp.location
    assert inp.site_name == [Site.LINKEDIN, Site.NAUKRI, Site.INDEED]


def test_discovery_config_defaults():
    """Verify JobDiscoveryConfig defaults to India and Hyderabad settings."""
    cfg = JobDiscoveryConfig()
    assert cfg.default_country == "india"
    assert "Hyderabad" in cfg.default_location
    assert cfg.primary_source == "linkedin"
    assert "linkedin" in cfg.enabled_sources
    assert "naukri" in cfg.enabled_sources
    assert "indeed" in cfg.enabled_sources
    assert len(cfg.search_terms) > 0
    assert any("Hyderabad" in loc for loc in cfg.locations)
