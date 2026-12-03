from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import yaml

from jobspy import scrape_jobs
from jobspy.model import Country
from jobspy.storage import JobDatabase, normalize_url

logger = logging.getLogger("jobspy.discovery")

DEFAULT_SEARCH_TERMS = [
    "Associate Software Engineer",
    "Software Engineer",
    "Java Developer",
    "Python Developer",
    "Full Stack Developer",
    "Frontend Developer",
    "Backend Developer",
    "SDE I",
    "Software Developer Intern",
    "Associate Data Scientist",
    "Data Analyst",
    "Data Engineer",
    "Machine Learning Engineer",
    "AI/ML Engineer",
    "AI Engineer",
    "Associate AI Engineer",
    "Generative AI Engineer",
    "LLM Engineer",
    "AML Engineer",
]

DEFAULT_LOCATIONS = [
    "Hyderabad, Telangana, India",
    "Bengaluru, Karnataka, India",
    "Pune, Maharashtra, India",
]


@dataclass
class JobDiscoveryConfig:
    enabled_sources: list[str] = field(
        default_factory=lambda: ["linkedin", "naukri", "indeed"]
    )
    primary_source: str = "linkedin"
    default_country: str = "india"
    default_location: str = "Hyderabad, Telangana, India"
    search_terms: list[str] = field(default_factory=lambda: list(DEFAULT_SEARCH_TERMS))
    locations: list[str] = field(default_factory=lambda: list(DEFAULT_LOCATIONS))
    remote_only: bool = False
    include_remote: bool = True
    results_wanted: int = 15
    hours_old: int | None = 72
    job_type: str | None = None
    fetch_description: bool = False
    delay_between_queries: float = 2.5
    output_dir: str = "output"
    csv_filename: str = "jobs.csv"
    db_filename: str = "jobs.db"
    fresher_only: bool = False
    min_relevance_score: int = 70

    @classmethod
    def from_yaml(cls, path: str | Path) -> JobDiscoveryConfig:
        p = Path(path)
        if not p.exists():
            logger.warning(
                f"Config file {p} not found; using India/Hyderabad default configuration."
            )
            return cls()
        with open(p, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        sources_section = data.get("sources", {})
        search_section = data.get("search", {})
        filter_section = data.get("filters", {})
        pacing_section = data.get("pacing", {})
        output_section = data.get("output", {})

        return cls(
            enabled_sources=sources_section.get(
                "enabled", ["linkedin", "naukri", "indeed"]
            ),
            primary_source=sources_section.get("primary", "linkedin"),
            default_country=search_section.get("country", "india"),
            default_location=search_section.get(
                "default_location", "Hyderabad, Telangana, India"
            ),
            search_terms=search_section.get("terms", DEFAULT_SEARCH_TERMS),
            locations=search_section.get("locations", DEFAULT_LOCATIONS),
            remote_only=filter_section.get("remote_only", False),
            include_remote=filter_section.get("include_remote", True),
            results_wanted=search_section.get("results_per_query", 15),
            hours_old=filter_section.get("hours_old", 72),
            job_type=filter_section.get("job_type", None),
            fetch_description=search_section.get("fetch_description", False),
            delay_between_queries=pacing_section.get("delay_between_queries", 2.5),
            output_dir=output_section.get("directory", "output"),
            csv_filename=output_section.get("csv_file", "jobs.csv"),
            db_filename=output_section.get("db_file", "jobs.db"),
            fresher_only=filter_section.get("fresher_only", False),
            min_relevance_score=filter_section.get("min_relevance_score", 70),
        )


@dataclass
class SearchCompletenessReport:
    queries_attempted: int = 0
    queries_completed: int = 0
    queries_failed: int = 0
    pages_processed: int = 0
    raw_records_collected: int = 0
    unique_jobs_retained: int = 0
    duplicates_removed: int = 0
    jobs_passed_threshold: int = 0
    jobs_rejected_low_score: int = 0
    missing_application_url: int = 0
    missing_description: int = 0
    incomplete_metadata: int = 0
    ineligible_excluded: int = 0
    source_errors: dict[str, list[str]] = field(default_factory=dict)
    source_telemetry: dict[str, list[dict[str, object]]] = field(default_factory=dict)
    is_estimate: bool = False

    def summary_text(self) -> str:
        err_summary = (
            "\n".join(
                f"    - {site}: {'; '.join(set(errs))}"
                for site, errs in self.source_errors.items()
                if errs
            )
            or "    None"
        )

        return f"""================================================================================
       SOFTWARE, DATA & AI JOB DISCOVERY COMPLETENESS REPORT
================================================================================
[Execution Statistics]
  - Search queries attempted:    {self.queries_attempted}
  - Search queries completed:    {self.queries_completed}
  - Search queries failed:       {self.queries_failed}
  - Raw records collected:       {self.raw_records_collected}
  - Duplicates detected/removed: {self.duplicates_removed}

[Relevance Scoring & Filtering (Threshold >= 70/100)]
  - Jobs evaluated:              {self.raw_records_collected}
  - Jobs meeting score >= 70:    {self.jobs_passed_threshold}
  - Rejected (low score/non-tech):{self.jobs_rejected_low_score}
  - Total unique jobs retained:  {self.unique_jobs_retained}

[Data Quality Audit]
  - Missing application URL:     {self.missing_application_url}
  - Missing job description:     {self.missing_description}
  - Incomplete metadata:         {self.incomplete_metadata}

[Source Errors / Warnings]
{err_summary}

[Coverage & Compliance Notes]
  Only positions strictly verified in Software Development, Data Science, or
  Artificial Intelligence meeting a 0-100 score >= 70 are retained and recommended.
  Priority 1: Hyderabad | Priority 2: Remote (India) | Priority 3: Bengaluru.
================================================================================"""


class JobDiscoveryRunner:
    """Executes multi-query India job discovery with deduplication and persistence."""

    def __init__(self, config: JobDiscoveryConfig) -> None:
        self.config = config
        self.output_dir = Path(config.output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.db = JobDatabase(self.output_dir / config.db_filename)

    def run(
        self,
        terms_override: list[str] | None = None,
        locations_override: list[str] | None = None,
        sources_override: list[str] | None = None,
        max_results_override: int | None = None,
        remote_override: bool | None = None,
    ) -> tuple[pd.DataFrame, SearchCompletenessReport]:
        terms = terms_override or self.config.search_terms
        locations = locations_override or [self.config.default_location]
        sources = sources_override or self.config.enabled_sources
        results_wanted = max_results_override or self.config.results_wanted
        is_remote = (
            self.config.remote_only if remote_override is None else remote_override
        )

        report = SearchCompletenessReport()
        all_raw_dfs: list[pd.DataFrame] = []

        total_runs = len(terms) * len(locations)
        run_idx = 0

        logger.info(
            f"Starting Job Discovery run: {len(terms)} roles x {len(locations)} locations = {total_runs} queries"
        )

        for term in terms:
            for loc in locations:
                run_idx += 1
                report.queries_attempted += 1
                logger.info(
                    f"[{run_idx}/{total_runs}] Searching: '{term}' in '{loc}' on {sources}..."
                )

                try:
                    df = scrape_jobs(
                        site_name=sources,
                        search_term=term,
                        location=loc,
                        country_indeed=Country.INDIA,
                        is_remote=is_remote,
                        results_wanted=results_wanted,
                        hours_old=self.config.hours_old,
                        job_type=self.config.job_type,
                        fetch_description=self.config.fetch_description,
                        verbose=1,
                    )
                    raw_count = len(df)
                    report.raw_records_collected += raw_count

                    errors_attr = (
                        df.attrs.get("errors", {}) if hasattr(df, "attrs") else {}
                    )
                    telemetry_attr = (
                        df.attrs.get("telemetry", {}) if hasattr(df, "attrs") else {}
                    )
                    for s, err in errors_attr.items():
                        report.source_errors.setdefault(s, []).append(str(err))
                    for s, tel in telemetry_attr.items():
                        report.pages_processed += int(
                            tel.get("pages_retrieved", 0) or 0
                        )
                        report.source_telemetry.setdefault(s, []).append(tel)

                    if errors_attr and len(errors_attr) >= len(sources) and df.empty:
                        report.queries_failed += 1
                    else:
                        report.queries_completed += 1

                    if not df.empty:
                        all_raw_dfs.append(df)

                except Exception as e:
                    report.queries_failed += 1
                    logger.error(f"Failed query '{term}' in '{loc}': {e}")
                    report.source_errors.setdefault("general", []).append(str(e))

                if run_idx < total_runs and self.config.delay_between_queries > 0:
                    time.sleep(self.config.delay_between_queries)

        if all_raw_dfs:
            combined_raw = pd.concat(all_raw_dfs, ignore_index=True)
            combined_raw["clean_url"] = combined_raw["job_url"].apply(normalize_url)
            intra_dups = combined_raw.duplicated(
                subset=["clean_url"], keep="first"
            ).sum()
            report.duplicates_removed += int(intra_dups)

            unique_run_df = combined_raw.drop_duplicates(
                subset=["clean_url"], keep="first"
            )

            # Persist to SQLite with strict min_relevance_score (70)
            db_stats = self.db.upsert_jobs(
                unique_run_df, min_score=self.config.min_relevance_score
            )
            report.duplicates_removed += db_stats["duplicates_merged"]
            report.jobs_passed_threshold = (
                db_stats["new_jobs"] + db_stats["updated_jobs"]
            )
            report.jobs_rejected_low_score = db_stats["filtered_low_score"]

            logger.info(
                f"SQLite Storage Stats: {db_stats['new_jobs']} new, "
                f"{db_stats['duplicates_merged']} cross-portal merged, "
                f"{db_stats['updated_jobs']} updated, "
                f"{db_stats['filtered_low_score']} filtered out below score {self.config.min_relevance_score}."
            )

        # Retrieve current full database state filtered by min_relevance_score (70)
        all_jobs_df = self.db.fetch_all(min_score=self.config.min_relevance_score)
        report.unique_jobs_retained = len(all_jobs_df)

        if not all_jobs_df.empty:
            report.missing_application_url = int(
                all_jobs_df["job_url"].isna().sum()
            ) + int((all_jobs_df["job_url"] == "").sum())
            report.missing_description = int(
                all_jobs_df["description"].isna().sum()
            ) + int((all_jobs_df["description"] == "").sum())
            report.incomplete_metadata = int(
                (
                    all_jobs_df["company"].isna()
                    | (all_jobs_df["company"] == "")
                    | all_jobs_df["location"].isna()
                ).sum()
            )

        csv_path = self.output_dir / self.config.csv_filename
        all_jobs_df.to_csv(csv_path, index=False, encoding="utf-8")
        logger.info(f"Saved {len(all_jobs_df)} verified jobs to {csv_path}")

        return all_jobs_df, report
