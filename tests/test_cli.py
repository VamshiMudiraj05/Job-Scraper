from unittest.mock import patch

import pandas as pd

from jobspy.cli import main, parser


def test_cli_parser_defaults():
    p = parser()
    args = p.parse_args([])
    assert args.location == "Hyderabad, Telangana, India"
    assert args.site_name == ["linkedin", "naukri", "indeed"]
    assert args.country_indeed == "india"


def test_cli_help(capsys):
    try:
        main(["--help"])
    except SystemExit as e:
        assert e.code == 0
    captured = capsys.readouterr()
    assert "Hyderabad" in captured.out
    assert "linkedin" in captured.out


def test_cli_csv_and_db_export(tmp_path):
    csv_file = str(tmp_path / "output.csv")
    db_file = str(tmp_path / "output.db")

    mock_df = pd.DataFrame(
        [
            {
                "id": "li-1",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/1",
                "title": "Java Developer",
                "company": "Cognizant",
                "location": "Hyderabad, Telangana, India",
                "date_posted": "2026-10-29",
                "job_type": "fulltime",
                "is_remote": False,
                "min_amount": None,
                "max_amount": None,
                "currency": None,
                "interval": None,
            }
        ]
    )
    mock_df.attrs = {"errors": {}, "warnings": {}}

    with patch("jobspy.cli.scrape_jobs", return_value=mock_df):
        ret = main(
            ["Java Developer", "--site", "linkedin", "-o", csv_file, "--db", db_file]
        )
        assert ret == 0
        assert (tmp_path / "output.csv").exists()
        assert (tmp_path / "output.db").exists()
