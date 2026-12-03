from __future__ import annotations

import math
import random
import re
import time
from datetime import date, datetime, timezone

from pydantic import ValidationError

from jobspy.model import (
    Compensation,
    CompensationInterval,
    Country,
    JobPost,
    JobType,
    Location,
    Scraper,
    ScraperInput,
)
from jobspy.naukri.constant import (
    headers,
    india_time,
    internship_params,
    job_page_headers,
    job_type_labels,
    jobs_per_page,
    search_params,
)
from jobspy.naukri.model import Job, JobDetails, JobSearch, Row, Salary, Shared
from jobspy.naukri.util import generate_nkparam
from jobspy.util import (
    TLSRotating,
    backoff_delay,
    check_status,
    create_session,
    description_fields,
    parse_relative_date,
    plain_converter,
    too_old,
    utc_date,
)


class Naukri(Scraper):
    base_url = "https://www.naukri.com"
    search_url = f"{base_url}/jobapi/v3/search"
    job_page_url = f"{base_url}/jobapi/v4/job"
    delay = (3, 7)

    def _get_search_page_with_retry(
        self, params: dict[str, str | int], page: int, max_retries: int = 3
    ) -> object | None:
        for attempt in range(1, max_retries + 1):
            try:
                response = self.session.get(
                    self.search_url,
                    params=params | {"pageNo": page},
                    headers=headers | {"nkparam": generate_nkparam("srp")},
                    timeout=15,
                )
                self.telemetry.last_status_code = response.status_code
                if response.status_code == 400 and page > 1:
                    return None
                if response.status_code == 406:
                    self.fail(
                        "response status code 406 (recaptcha required): "
                        "the address is rate limited, or the request token was "
                        "rejected (the public key in jobspy/naukri/constant.py "
                        "may be out of date)",
                        status_category="partial"
                        if self.telemetry.raw_records_collected > 0
                        else "rate_limited",
                    )
                    return None
                if response.status_code == 429:
                    self.telemetry.rate_limited = True
                    if attempt < max_retries:
                        time.sleep(backoff_delay(attempt, base=3.0))
                        continue
                    self.fail(
                        f"Naukri HTTP 429 rate limited at page {page}",
                        status_category="partial"
                        if self.telemetry.raw_records_collected > 0
                        else "rate_limited",
                    )
                    return None
                if response.status_code in (500, 502, 503, 504):
                    if attempt < max_retries:
                        time.sleep(backoff_delay(attempt, base=2.5))
                        continue
                    self.fail(
                        f"Naukri server error HTTP {response.status_code}",
                        status_category="partial"
                        if self.telemetry.raw_records_collected > 0
                        else "unavailable",
                    )
                    return None
                check_status(response)
                return response
            except Exception as e:
                if attempt < max_retries:
                    self.log.warning(
                        f"Naukri request error (attempt {attempt}/{max_retries}): {e}"
                    )
                    time.sleep(backoff_delay(attempt, base=2.5))
                    continue
                self.fail(
                    str(e),
                    status_category="partial"
                    if self.telemetry.raw_records_collected > 0
                    else "unavailable",
                )
                return None
        return None

    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        self.scraper_input = scraper_input
        self.session = create_session(TLSRotating(scraper_input.proxies), scraper_input)
        params = self._search_params()
        job_list: list[JobPost] = []
        seen: set[object] = set()
        first_page = page = scraper_input.offset // jobs_per_page + 1
        skip = scraper_input.offset % jobs_per_page

        while len(job_list) < scraper_input.results_wanted:
            if page > first_page:
                time.sleep(random.uniform(*self.delay))
            self.log.info(f"search page: {page}")
            response = self._get_search_page_with_retry(params, page)
            if response is None:
                break
            self.telemetry.pages_retrieved += 1
            try:
                result = JobSearch.model_validate(response.json())  # type: ignore[attr-defined]
                jobs = result.jobDetails or []
                last_page = math.ceil(result.noOfJobs / jobs_per_page)
                new_jobs = [job for job in jobs if job.get("jobId") not in seen]
                seen.update(job.get("jobId") for job in jobs)
                self.telemetry.raw_records_collected += len(new_jobs)
            except (ValidationError, ValueError, KeyError) as e:
                self.fail(
                    f"Naukri response parsing failed: {e}",
                    status_category="partial" if job_list else "extraction_failed",
                )
                break

            fresh = False
            for job in new_jobs[skip if page == first_page else 0 :]:
                try:
                    posted = self._extract_posted_timestamp(job)
                    if scraper_input.hours_old and (
                        posted <= 0 or too_old(posted, scraper_input.hours_old)
                    ):
                        continue
                    fresh = True
                    job_post = self._process_job(job, posted_override=posted)
                except Exception as e:
                    self.log.warning(f"skipping job: {e}")
                    continue
                if job_post:
                    job_list.append(job_post)
                    if len(job_list) >= scraper_input.results_wanted:
                        break

            if not fresh or page >= last_page:
                break
            page += 1

        return job_list

    @staticmethod
    def _extract_posted_timestamp(raw: dict[str, object]) -> float:
        """Extract reliable posting timestamp from footer label, createdDate, or DDMMYY jobId."""
        created_ms = Row.model_validate(raw).createdDate
        footer = str(raw.get("footerPlaceholderLabel") or "").strip()
        if footer:
            rel_date = parse_relative_date(footer)
            if rel_date is not None:
                return datetime(
                    rel_date.year, rel_date.month, rel_date.day, tzinfo=timezone.utc
                ).timestamp()

        if created_ms and created_ms > 0:
            return created_ms / 1000.0

        # Naukri jobId encodes creation date in DDMMYYxxxxxx prefix (e.g. 181126024011 -> 2026-11-18)
        job_id = str(raw.get("jobId") or "")
        if len(job_id) >= 6 and job_id[:6].isdigit():
            try:
                dd = int(job_id[0:2])
                mm = int(job_id[2:4])
                yy = 2000 + int(job_id[4:6])
                parsed = date(yy, mm, dd)
                if parsed <= datetime.now(timezone.utc).date():
                    return datetime(
                        parsed.year, parsed.month, parsed.day, tzinfo=timezone.utc
                    ).timestamp()
            except ValueError:
                pass
        return 0.0

    def _search_params(self) -> dict[str, str | int]:
        params = search_params | {"keyword": self.scraper_input.search_term or ""}
        job_type = self.scraper_input.job_type
        if job_type == JobType.INTERNSHIP:
            params |= internship_params
        elif job_type:
            self.warn(f"job_type {job_type.value} isn't supported, ignoring it")
        if loc := (self.scraper_input.location or "").strip():
            low_loc = loc.lower()
            if "remote" in low_loc:
                params["wfhType"] = 2
                city_part = loc.split(",")[0].strip()
                if city_part.lower() not in ("remote", "india", ""):
                    params["location"] = city_part
            elif low_loc not in ("india", "all india"):
                # Naukri ignores full "City, State, India" strings; pass clean city name
                params["location"] = loc.split(",")[0].strip()
        if hours_old := self.scraper_input.hours_old:
            params |= {"jobAge": math.ceil(hours_old / 24), "sort": "f"}
        if self.scraper_input.is_remote:
            params["wfhType"] = 2
        return params

    def _process_job(
        self, raw: dict[str, object], posted_override: float | None = None
    ) -> JobPost | None:
        job = Job.model_validate(raw)
        if self.scraper_input.easy_apply and job.companyApplyJob:
            return None

        job_id = job.jobId
        posted = (
            posted_override
            if posted_override is not None
            else self._extract_posted_timestamp(raw)
        )
        details = self._shared_fields(job)
        if self.scraper_input.fetch_description:
            fetched_posted, page = self._fetch_details(job_id) or (posted, {})
            if fetched_posted > 0:
                posted = fetched_posted
            if self.scraper_input.hours_old and (
                posted <= 0 or too_old(posted, self.scraper_input.hours_old)
            ):
                return None
            details |= {name: value for name, value in page.items() if value}

        labels = {label.type: label.label for label in job.placeholders}
        # e.g. "Hybrid - Pune, Bengaluru", "Remote", "India"
        work_mode, _, city = labels["location"].rpartition(" - ")
        if city == "Remote":
            work_mode = "Remote"

        return JobPost(
            id=f"nk-{job_id}",
            title=job.title,
            company=job.companyName,
            company_url=f"{self.base_url}/{job.staticUrl}" if job.staticUrl else None,
            location=Location(
                city=None if city in ("Remote", "India") else city,
                country=Country.INDIA,
            ),
            job_url=self.base_url + job.jdURL,
            date_posted=utc_date(posted),
            is_remote=work_mode == "Remote",
            work_from_home_type=work_mode or "Work from office",
            **self._parse_salary(job.salaryDetail, labels["salary"]).model_dump(),
            company_logo=job.logoPathV3,
            skills=job.tagsAndSkills.split(",") if job.tagsAndSkills else None,
            experience_range=job.experienceText,
            company_rating=job.AggregateRating,
            company_reviews_count=job.ReviewsCount,
        ).model_copy(update=details)

    @staticmethod
    def _shared_fields(job: Shared) -> dict[str, object]:
        """The fields a search row and a job page both carry."""
        if job.jobType == "internship":
            job_type = [JobType.INTERNSHIP]
        elif job.employmentType is None:
            raise ValueError("no employment type")
        else:
            parts = job.employmentType.split(", ")
            job_type = [
                job_type_labels[part] for part in parts if part in job_type_labels
            ]
        return {
            "job_type": job_type or None,
            "vacancy_count": job.vacancy or None,
            "job_url_direct": job.applyRedirectUrl or None,
        }

    @staticmethod
    def _parse_salary(salary: Salary, label: str) -> Compensation:
        if not salary.hideSalary:
            return Compensation(
                interval=CompensationInterval.YEARLY,
                min_amount=salary.minimumSalary,
                max_amount=salary.maximumSalary,
                currency=salary.currency,
            )
        if stipend := re.fullmatch(r"([\d,]+)/month", label):
            amount = float(stipend[1].replace(",", ""))
            return Compensation(
                interval=CompensationInterval.MONTHLY,
                min_amount=amount,
                max_amount=amount,
                currency="INR",
            )
        return Compensation()

    def _fetch_details(self, job_id: str) -> tuple[float, dict[str, object]] | None:
        try:
            response = self.session.get(
                f"{self.job_page_url}/{job_id}",
                headers=job_page_headers | {"nkparam": generate_nkparam(job_id)},
            )
            if response.status_code == 406:
                raise ValueError("response status code 406: rate limited")
            check_status(response)
            job = JobDetails.model_validate(response.json()["jobDetails"])
            posted = datetime.strptime(job.createdDate, "%Y-%m-%d %H:%M:%S")
            fields = description_fields(
                job.description, self.scraper_input.description_format
            )
            details = self._shared_fields(job) | {
                **fields,
                "company_industry": job.industry,
                "job_function": job.functionalArea,
                "company_description": plain_converter(job.details),
                "company_addresses": job.address or None,
            }
            return posted.replace(tzinfo=india_time).timestamp(), details
        except Exception as e:
            self.log.warning(f"job {job_id}: {e}")
            return None
