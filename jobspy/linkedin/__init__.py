from __future__ import annotations

import random
import re
import time
from datetime import date
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from bs4.element import Tag

from jobspy.linkedin.constant import (
    currencies,
    empty_page,
    headers,
    hourly_threshold,
    jobs_per_page,
    lower_limit,
    max_results,
    monthly_threshold,
    pay_intervals,
    salary_range,
    upper_limit,
)
from jobspy.linkedin.util import criteria, is_job_remote, parse_location
from jobspy.model import (
    Compensation,
    CompensationInterval,
    Country,
    JobPost,
    JobType,
    Scraper,
    ScraperInput,
    annual_factor,
)
from jobspy.util import (
    RequestsRotating,
    backoff_delay,
    check_status,
    create_session,
    description_fields,
    get_enum_from_job_type,
    parse_relative_date,
    plain_converter,
)


class LinkedIn(Scraper):
    base_url = "https://www.linkedin.com"
    delay = (2.0, 4.0)

    def __init__(self) -> None:
        super().__init__()
        self.pages_processed = 0
        self.raw_records_collected = 0
        self.rate_limited = False
        self.last_status_code: int | None = None

    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]:
        self.scraper_input = scraper_input
        self.session = create_session(
            RequestsRotating(scraper_input.proxies, clear_cookies=True),
            scraper_input,
            headers,
        )
        params = self._search_params()
        job_list: list[JobPost] = []
        seen: set[str] = set()
        first_start = start = scraper_input.offset
        page = 1
        consecutive_empty_pages = 0

        while len(job_list) < scraper_input.results_wanted and start < max_results:
            if start > first_start:
                time.sleep(random.uniform(*self.delay))
            self.log.info(f"search page: {page} (start={start})")

            response = self._get_search_page_with_retry(params, start)
            if response is None:
                # Retry failed or rate limited - stop pagination and return collected jobs
                break

            self.pages_processed = page
            self.telemetry.pages_retrieved = page

            soup = BeautifulSoup(response.text, "html.parser")
            job_cards = soup.find_all(class_="base-search-card")
            if not job_cards:
                if (
                    response.text.strip() != empty_page
                    and "authwall" in response.text.lower()
                ):
                    self.telemetry.auth_required = True
                    self.telemetry.status_category = (
                        "partial" if job_list else "auth_required"
                    )
                    self.warn(
                        "LinkedIn returned authwall/verification challenge. Stopping pagination."
                    )
                    break
                elif response.text.strip() != empty_page and not soup.find_all("li"):
                    self.telemetry.extraction_failed = True
                    self.telemetry.status_category = (
                        "partial" if job_list else "extraction_failed"
                    )
                    self.warn("Unexpected page with no jobs (throttled or DOM changed)")
                    break
                elif start:
                    self.log.info(
                        f"End of accessible LinkedIn listings reached at start={start}."
                    )
                else:
                    self.log.info(
                        f"No jobs found for query '{scraper_input.search_term}' in '{scraper_input.location}'."
                    )
                consecutive_empty_pages += 1
                if consecutive_empty_pages >= 2 or start == 0:
                    break
                start += jobs_per_page
                page += 1
                continue

            consecutive_empty_pages = 0
            new_cards: list[tuple[str, Tag]] = []
            for job_card in job_cards:
                job_id = str(job_card.get("data-entity-urn", "")).split(":")[-1]
                if job_id and job_id not in seen:
                    seen.add(job_id)
                    new_cards.append((job_id, job_card))

            self.raw_records_collected += len(new_cards)
            self.telemetry.raw_records_collected = self.raw_records_collected

            for job_id, job_card in new_cards:
                try:
                    job_post = self._process_job(job_card, job_id)
                except Exception as e:
                    self.log.warning(f"skipping job {job_id}: {e}")
                    continue
                job_list.append(job_post)
                if len(job_list) >= scraper_input.results_wanted:
                    break

            if not new_cards:
                self.log.info("No new unique jobs on page; end of results reached.")
                break

            # Advance by the number of cards found or standard batch
            step = max(len(job_cards), jobs_per_page)
            start += step
            page += 1

        if start >= max_results:
            self.log.info(
                f"Reached LinkedIn's public guest search limit of {max_results} results."
            )

        return job_list

    def _get_search_page_with_retry(
        self, params: dict[str, str | int], start: int, max_retries: int = 3
    ) -> requests.Response | None:
        """Fetch search page with exponential backoff on 429 and transient errors."""
        url = f"{self.base_url}/jobs-guest/jobs/api/seeMoreJobPostings/search"
        backoff = 3.0
        for attempt in range(1, max_retries + 1):
            try:
                response = self.session.get(
                    url, params={**params, "start": start}, timeout=15
                )
                self.last_status_code = response.status_code
                self.telemetry.last_status_code = response.status_code
                if response.status_code == 200:
                    return response
                elif response.status_code == 429:
                    self.rate_limited = True
                    self.telemetry.rate_limited = True
                    if attempt < max_retries:
                        sleep_time = backoff_delay(attempt, base=backoff)
                        self.log.warning(
                            f"LinkedIn HTTP 429 (rate limited) on start={start}. "
                            f"Backing off for {sleep_time:.1f}s (attempt {attempt}/{max_retries})..."
                        )
                        time.sleep(sleep_time)
                        continue
                    else:
                        self.telemetry.status_category = (
                            "partial"
                            if self.raw_records_collected > 0
                            else "rate_limited"
                        )
                        self.warn(
                            f"LinkedIn rate limit reached (HTTP 429) at start={start}. "
                            "Stopping further requests for this query to protect IP. Retaining partial results."
                        )
                        return None
                elif response.status_code in (500, 502, 503, 504):
                    if attempt < max_retries:
                        sleep_time = backoff_delay(attempt, base=backoff)
                        self.log.warning(
                            f"LinkedIn server error HTTP {response.status_code}. "
                            f"Retrying in {sleep_time:.1f}s (attempt {attempt}/{max_retries})..."
                        )
                        time.sleep(sleep_time)
                        continue
                    else:
                        self.fail(
                            f"LinkedIn server error HTTP {response.status_code} after {max_retries} attempts",
                            status_category="partial"
                            if self.raw_records_collected > 0
                            else "unavailable",
                        )
                        return None
                else:
                    check_status(response)
                    return response
            except (
                requests.exceptions.RequestException,
                ConnectionError,
                TimeoutError,
            ) as e:
                if attempt < max_retries:
                    sleep_time = backoff_delay(attempt, base=backoff)
                    self.log.warning(
                        f"Network error: {e}. Retrying in {sleep_time:.1f}s (attempt {attempt}/{max_retries})..."
                    )
                    time.sleep(sleep_time)
                else:
                    self.fail(
                        f"Network error after {max_retries} retries: {e}",
                        status_category="partial"
                        if self.raw_records_collected > 0
                        else "unavailable",
                    )
                    return None
            except Exception as e:
                self.fail(str(e), status_category="unavailable")
                return None
        return None

    def _search_params(self) -> dict[str, str | int]:
        scraper_input = self.scraper_input
        params: dict[str, str | int | None] = {
            "keywords": scraper_input.search_term,
            "location": scraper_input.location,
            "distance": scraper_input.distance,
        }
        # Remote work filter: f_WT=2 corresponds to Remote on LinkedIn
        if scraper_input.is_remote:
            params["f_WT"] = "2"

        # Job type filter: f_JT mapping
        if scraper_input.job_type:
            jt_map = {
                JobType.FULL_TIME: "F",
                JobType.PART_TIME: "P",
                JobType.CONTRACT: "C",
                JobType.TEMPORARY: "T",
                JobType.INTERNSHIP: "I",
                JobType.VOLUNTEER: "V",
                JobType.OTHER: "O",
            }
            if scraper_input.job_type in jt_map:
                params["f_JT"] = jt_map[scraper_input.job_type]
            else:
                self.warn(
                    f"job_type {scraper_input.job_type.value} isn't supported on LinkedIn, ignoring it"
                )

        if scraper_input.easy_apply:
            params["f_AL"] = "true"
        if scraper_input.linkedin_company_ids:
            params["f_C"] = ",".join(map(str, scraper_input.linkedin_company_ids))
        if scraper_input.hours_old:
            params["f_TPR"] = f"r{scraper_input.hours_old * 3600}"
        return {name: value for name, value in params.items() if value is not None}

    def _process_job(self, job_card: Tag, job_id: str) -> JobPost:
        title_tag = job_card.find("h3", class_="base-search-card__title")
        if title_tag is None:
            # Fallback search for title
            title_tag = job_card.find(class_=re.compile(r"title", re.I))
            if title_tag is None:
                raise ValueError("no title")
        title = title_tag.get_text(strip=True)

        company_tag = job_card.find("h4", class_="base-search-card__subtitle")
        company = company_tag.get_text(strip=True) if company_tag else None
        company_link = company_tag.find("a", href=True) if company_tag else None
        company_url = str(company_link["href"]).split("?")[0] if company_link else None

        location_tag = job_card.find("span", class_="job-search-card__location")
        if location_tag is not None:
            location = parse_location(location_tag.text.strip())
        elif self.scraper_input.location:
            location = parse_location(self.scraper_input.location)
        else:
            location = parse_location("Hyderabad, Telangana, India")

        time_tag = job_card.find("time")
        date_posted = None
        if time_tag:
            dt_attr = time_tag.get("datetime")
            if dt_attr:
                try:
                    date_posted = date.fromisoformat(str(dt_attr)[:10])
                except ValueError:
                    date_posted = parse_relative_date(str(dt_attr))
            if date_posted is None:
                date_posted = parse_relative_date(time_tag.get_text(" ", strip=True))

        job_link = job_card.find("a", class_="base-card__full-link", href=True)
        job_url = (
            str(job_link["href"]).split("?")[0]
            if job_link
            else f"{self.base_url}/jobs/view/{job_id}"
        )

        job_details = (
            self._fetch_details(job_id) if self.scraper_input.fetch_description else {}
        )
        remote_flag = is_job_remote(title, location)
        work_mode = "Remote" if remote_flag else None
        if (
            not work_mode
            and "hybrid" in f"{title} {location.display_location()}".lower()
        ):
            work_mode = "Hybrid"

        return JobPost(
            id=f"li-{job_id}",
            title=title,
            company=company,
            company_url=company_url,
            location=location,
            is_remote=remote_flag,
            work_from_home_type=work_mode,
            date_posted=date_posted,
            job_url=job_url,
        ).model_copy(update=job_details)

    @staticmethod
    def _parse_salary(text: str) -> Compensation:
        """ "$117,000.00/yr - $234,000.00/yr" or "₹500,000 - ₹1,000,000" """
        match = re.fullmatch(
            r"([^\d\s]+) ?([\d,]+(?:\.\d\d)?)(/\w+)? - [^\d\s]+ ?([\d,]+(?:\.\d\d)?)(/\w+)?",
            " ".join(text.split()),
        )
        if not match:
            return Compensation()
        currency, low, interval, high, _ = match.groups()
        return Compensation(
            interval=pay_intervals.get(interval or "/yr"),
            min_amount=float(low.replace(",", "")),
            max_amount=float(high.replace(",", "")),
            currency=currencies.get(currency, currency),
        )

    @staticmethod
    def _guess_salary(description: str | None) -> Compensation:
        """The first "$min - $max" of the text; the interval from the size of the amounts"""
        match = salary_range.search(description or "")
        if not match:
            return Compensation()
        low, high = (float(match[i].replace(",", "")) for i in (1, 3))
        if match[2] or match[4]:
            low, high = (round(x * 1000, 2) if x < 1000 else x for x in (low, high))
        if low < 1:
            return Compensation()
        if low < hourly_threshold:
            interval, below = CompensationInterval.HOURLY, hourly_threshold
        elif low < monthly_threshold:
            interval, below = CompensationInterval.MONTHLY, monthly_threshold
        else:
            interval, below = CompensationInterval.YEARLY, upper_limit + 1
        factor = annual_factor[interval.value]
        if high >= below or not (
            lower_limit <= low * factor < high * factor <= upper_limit
        ):
            return Compensation()
        return Compensation(
            interval=interval, min_amount=low, max_amount=high, currency="USD"
        )

    def _fetch_details(self, job_id: str) -> dict[str, object]:
        """
        The job page's description, pay, logo and criteria; empty when the page can't be read
        """
        try:
            time.sleep(random.uniform(0.5, 1.2))
            response = self.session.get(
                f"{self.base_url}/jobs/view/{job_id}", timeout=15
            )
            if response.status_code == 429:
                self.warn(f"Rate limited (429) fetching details for job {job_id}")
                return {}
            check_status(response)
        except Exception as e:
            self.log.warning(f"job {job_id}: {e}")
            return {}
        path = urlparse(response.url).path
        if not path.startswith("/jobs/view/"):
            self.log.warning(f"job {job_id}: redirected to {path}")
            return {}

        soup = BeautifulSoup(response.text, "html.parser")
        div_content = soup.find("div", class_="show-more-less-html__markup")
        if div_content:
            div_content.attrs.clear()
        html = div_content.prettify(formatter="html") if div_content else None
        fields = description_fields(html, self.scraper_input.description_format)
        logo_image = soup.find("img", class_="artdeco-entity-image")
        salary_tag = soup.find("div", class_="compensation__salary")
        employment_type = criteria(soup, "Employment type")
        job_type = (
            get_enum_from_job_type(employment_type.lower().replace("-", ""))
            if employment_type
            else None
        )
        job_level = criteria(soup, "Seniority level")
        pay = self._parse_salary(salary_tag.get_text() if salary_tag else "")
        source = None
        if pay == Compensation() and self.scraper_input.country_indeed == Country.USA:
            pay, source = self._guess_salary(plain_converter(html)), "description"
        return {
            **fields,
            **pay.model_dump(),
            "salary_source": source,
            "job_type": [job_type] if job_type else None,
            "job_level": job_level.lower() if job_level else None,
            "job_function": criteria(soup, "Job function"),
            "company_industry": criteria(soup, "Industries"),
            "company_logo": logo_image.get("data-delayed-url") if logo_image else None,
        }
