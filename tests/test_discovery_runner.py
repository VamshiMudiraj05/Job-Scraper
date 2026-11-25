from unittest.mock import patch

import pandas as pd

from jobspy.discovery import (
    JobDiscoveryConfig,
    JobDiscoveryRunner,
)


def test_discovery_runner_multi_query(tmp_path):
    config = JobDiscoveryConfig(
        search_terms=["Java Developer", "Python Developer"],
        locations=["Hyderabad, Telangana, India"],
        enabled_sources=["linkedin"],
        results_wanted=2,
        delay_between_queries=0.0,
        output_dir=str(tmp_path),
        csv_filename="test_jobs.csv",
        db_filename="test_jobs.db",
    )

    mock_df1 = pd.DataFrame(
        [
            {
                "id": "li-10",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/10",
                "title": "Java Developer",
                "company": "Infosys",
                "location": "Hyderabad",
                "date_posted": "2026-10-29",
                "description": "Fresher role",
            }
        ]
    )
    mock_df1.attrs = {"errors": {}, "warnings": {}}

    mock_df2 = pd.DataFrame(
        [
            {
                "id": "li-20",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/20",
                "title": "Python Developer",
                "company": "Wipro",
                "location": "Hyderabad",
                "date_posted": "2026-10-29",
                "description": "Python data role",
            }
        ]
    )
    mock_df2.attrs = {"errors": {}, "warnings": {}}

    runner = JobDiscoveryRunner(config)

    with patch("jobspy.discovery.scrape_jobs", side_effect=[mock_df1, mock_df2]):
        jobs_df, report = runner.run()

        assert report.queries_attempted == 2
        assert report.queries_completed == 2
        assert report.queries_failed == 0
        assert report.unique_jobs_retained == 2
        assert (tmp_path / "test_jobs.csv").exists()
        assert (tmp_path / "test_jobs.db").exists()

        summary = report.summary_text()
        assert "Search queries attempted:    2" in summary
        assert "Total unique jobs retained:  2" in summary


def test_discovery_config_from_yaml(tmp_path):
    yaml_content = """
sources:
  enabled:
    - linkedin
    - naukri
  primary: linkedin
search:
  country: india
  default_location: "Bengaluru, Karnataka, India"
  results_per_query: 20
  terms:
    - "AI Engineer"
"""
    cfg_file = tmp_path / "custom_config.yaml"
    cfg_file.write_text(yaml_content, encoding="utf-8")

    cfg = JobDiscoveryConfig.from_yaml(cfg_file)
    assert cfg.enabled_sources == ["linkedin", "naukri"]
    assert cfg.primary_source == "linkedin"
    assert cfg.default_location == "Bengaluru, Karnataka, India"
    assert cfg.results_wanted == 20
    assert cfg.search_terms == ["AI Engineer"]
