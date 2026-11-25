from __future__ import annotations

import argparse
import io
import logging
import os
import signal
import sys
import textwrap
from collections.abc import Sequence
from functools import partial
from importlib.metadata import version
from pathlib import Path

from jobspy import scrape_jobs
from jobspy.discovery import (
    JobDiscoveryConfig,
    JobDiscoveryRunner,
    SearchCompletenessReport,
)
from jobspy.model import JobType
from jobspy.records import (
    DEFAULT_SITES,
    FIELDS,
    PREVIEW,
    REGIONAL,
    commas,
    lines,
    save,
    save_path,
)
from jobspy.storage import JobDatabase, classify_fresher_eligibility

try:
    pkg_version = version("python-jobspy")
except Exception:
    pkg_version = "1.4.1"

DESCRIPTION = """\
Search job boards (LinkedIn, Naukri, Indeed) and print one JSON object per job (JSON Lines) on stdout.
Fields a board did not give are left out.
Default: 5 jobs from each board; --site picks boards, -n sets the count.
Default location: Hyderabad, Telangana, India.
Errors and warnings go to stderr.

examples:
  jobspy "Java Developer" --site linkedin --location Hyderabad -n 20
  jobspy "Full Stack Developer" --site linkedin,naukri,indeed --location Hyderabad
  jobspy "AI Engineer" --remote --location India -o jobs.csv

exit codes:
  0    at least one board answered, also with no jobs
  1    every board failed
  2    usage error
  130  interrupted
"""


def listing(title: str, names: Sequence[str]) -> str:
    text = textwrap.fill(
        ", ".join(names), 78, initial_indent="  ", subsequent_indent="  "
    )
    return f"{title}:\n{text}\n"


EPILOG = "\n".join(
    [
        f"board names:\n  {', '.join(DEFAULT_SITES)} (default)\n  {REGIONAL}\n",
        listing("job types", [t.value for t in JobType]),
        listing("default fields", PREVIEW),
        listing(
            "other fields (--fields takes any of these, or all)",
            [f for f in FIELDS if f not in PREVIEW],
        ),
    ]
)


def proxies(text: str) -> list[str]:
    if not os.path.isfile(text):
        return commas(text)
    try:
        rows = Path(text).read_text(encoding="utf-8").splitlines()
    except OSError as error:
        reason = error.strerror or error
        raise argparse.ArgumentTypeError(f"cannot read {text}: {reason}") from None
    return [entry for row in rows if (entry := row.strip()) and entry[0] != "#"]


def output_path(text: str) -> str:
    try:
        return save_path(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def fields(text: str) -> list[str]:
    names = FIELDS if text == "all" else commas(text)
    if unknown := [name for name in names if name not in FIELDS]:
        raise argparse.ArgumentTypeError(
            f"unknown {', '.join(unknown)}; use all or any of {', '.join(FIELDS)}"
        )
    return list(dict.fromkeys(names))


def parser() -> argparse.ArgumentParser:
    formatter = partial(argparse.RawDescriptionHelpFormatter, max_help_position=30)
    p = argparse.ArgumentParser(
        prog="jobspy",
        usage="%(prog)s [QUERY] [options]",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=formatter,
        argument_default=argparse.SUPPRESS,
        allow_abbrev=False,
    )
    if sys.version_info >= (3, 14):
        p.color = False
    p.add_argument("-V", "--version", action="version", version=pkg_version)
    add = p.add_argument_group("search").add_argument
    add("search_term", nargs="?", metavar="QUERY", help="search term")
    add(
        "--location",
        metavar="TEXT",
        default="Hyderabad, Telangana, India",
        help="city, state or country (default: Hyderabad, Telangana, India)",
    )
    add("--distance", metavar="N", help="miles (default 50)")
    add("--remote", dest="is_remote", action="store_true", help="remote jobs only")
    add("--job-type", metavar="T", help="one of the job types below")
    add("--hours-old", metavar="N", help="posted in the last N hours")
    add("--easy-apply", action="store_true", help="jobs hosted on the board")
    add(
        "--country-indeed",
        metavar="C",
        default="india",
        help="Indeed country (default: india)",
    )
    add("-n", "--results-wanted", metavar="N", default=5, help="per board (default 5)")
    add("--offset", metavar="N", help="skip the first N results")
    add = p.add_argument_group("boards").add_argument
    add(
        "--site",
        dest="site_name",
        type=commas,
        default=DEFAULT_SITES,
        metavar="LIST",
        help="comma list (default: see board names below)",
    )
    add(
        "--fetch-description",
        action="store_true",
        help="fetch each job's page (one request per job)",
    )
    add("--description-format", metavar="F", help="markdown (default), html, plain")
    add("--enforce-annual-salary", action="store_true", help="convert pay to yearly")
    add(
        "--linkedin-company-ids",
        type=commas,
        metavar="IDS",
        help="LinkedIn company ids",
    )
    add(
        "--proxies",
        type=proxies,
        metavar="LIST",
        help="a URL, a comma list, or a file with one per line",
    )
    add("--ca-cert", metavar="PATH", help="CA bundle for the proxy")
    add("--user-agent", metavar="TEXT", help="User-Agent header")
    add = p.add_argument_group("discovery & india automation").add_argument
    add(
        "--discover",
        action="store_true",
        help="run multi-query India discovery using config.yaml",
    )
    add(
        "--config",
        metavar="FILE",
        help="path to custom YAML/JSON discovery config file",
    )
    add(
        "--fresher",
        dest="fresher_only",
        action="store_true",
        help="filter for fresher / entry-level jobs",
    )
    add(
        "--min-score",
        type=int,
        default=70,
        metavar="N",
        help="minimum relevance score threshold (default 70)",
    )
    add("--db", metavar="FILE", help="persist jobs incrementally to SQLite database")
    add(
        "--report",
        action="store_true",
        help="print search completeness report on stderr",
    )
    add = p.add_argument_group("output").add_argument
    add("--fields", type=fields, metavar="LIST", help="see below")
    add(
        "-o",
        "--output",
        type=output_path,
        metavar="FILE",
        help="also save full records (.csv, .json or .jsonl)",
    )
    level = p.add_argument_group("diagnostics", "stderr shows warnings by default")
    add = level.add_mutually_exclusive_group().add_argument
    add("-q", "--quiet", action="store_const", dest="verbose", const=0, help="errors")
    add("-v", "--verbose", action="store_const", dest="verbose", const=2, help="info")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    p = parser()
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        p.print_help()
        return 0
    parsed_args = vars(p.parse_args(argv))

    # Check for discovery mode
    discover_mode = parsed_args.pop("discover", False)
    config_file = parsed_args.pop("config", None)
    db_file = parsed_args.pop("db", None)
    fresher_only = parsed_args.pop("fresher_only", False)
    min_score = parsed_args.pop("min_score", 70)
    show_report = parsed_args.pop("report", False)

    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(format="%(levelname)s: %(name)s: %(message)s")

    if discover_mode or config_file:
        cfg_path = config_file or "config.yaml"
        cfg = JobDiscoveryConfig.from_yaml(cfg_path)
        if fresher_only:
            cfg.fresher_only = True
        if min_score:
            cfg.min_relevance_score = min_score
        runner = JobDiscoveryRunner(cfg)
        terms = [parsed_args["search_term"]] if "search_term" in parsed_args else None
        locs = [parsed_args["location"]] if "location" in parsed_args else None
        sites = parsed_args.get("site_name")
        jobs_df, report = runner.run(
            terms_override=terms,
            locations_override=locs,
            sources_override=sites,
            max_results_override=parsed_args.get("results_wanted"),
            remote_override=parsed_args.get("is_remote"),
        )
        print(report.summary_text(), file=sys.stderr)
        return 0

    names, output = parsed_args.pop("fields", PREVIEW), parsed_args.pop("output", None)
    try:
        jobs = scrape_jobs(**parsed_args)
    except ValueError as error:
        p.error(str(error))

    if fresher_only and not jobs.empty:
        jobs["fresher_cat"] = jobs.apply(
            lambda r: classify_fresher_eligibility(
                r.get("title"),
                r.get("description"),
                r.get("experience_range"),
                r.get("job_type"),
            ),
            axis=1,
        )
        jobs = jobs[jobs["fresher_cat"].isin(["confirmed", "likely"])].drop(
            columns=["fresher_cat"]
        )

    if db_file and not jobs.empty:
        database = JobDatabase(db_file)
        stats = database.upsert_jobs(jobs, min_score=min_score)
        print(
            f"SQLite DB: {stats['new_jobs']} new, {stats['duplicates_merged']} merged, {stats['updated_jobs']} updated, {stats['filtered_low_score']} filtered (< {min_score}) in {db_file}",
            file=sys.stderr,
        )

    if show_report:
        rep = SearchCompletenessReport(
            queries_attempted=1,
            queries_completed=1 if not jobs.empty else 0,
            queries_failed=1 if jobs.empty else 0,
            pages_processed=1,
            raw_records_collected=len(jobs),
            unique_jobs_retained=len(jobs),
            missing_application_url=int(jobs["job_url"].isna().sum())
            if not jobs.empty
            else 0,
            missing_description=int(jobs["description"].isna().sum())
            if not jobs.empty
            else 0,
            incomplete_metadata=int(
                (jobs["company"].isna() | jobs["location"].isna()).sum()
            )
            if not jobs.empty
            else 0,
            source_errors=jobs.attrs.get("errors", {}),
        )
        print(rep.summary_text(), file=sys.stderr)

    failed = jobs.empty and set(parsed_args["site_name"]) <= jobs.attrs["errors"].keys()
    if output and not failed:
        try:
            save(jobs, output)
        except OSError as error:
            p.error(f"cannot write {output}: {error.strerror or error}")
        print(f"saved {len(jobs)} jobs to {output}", file=sys.stderr)
    try:
        sys.stdout.writelines(lines(jobs, names))
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    return int(failed)
