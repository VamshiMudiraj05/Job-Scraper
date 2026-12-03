from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FilePath,
    field_validator,
    model_serializer,
    model_validator,
)


class JobType(Enum):
    FULL_TIME = "fulltime"
    PART_TIME = "parttime"
    CONTRACT = "contract"
    TEMPORARY = "temporary"
    INTERNSHIP = "internship"
    PER_DIEM = "perdiem"
    OTHER = "other"
    VOLUNTEER = "volunteer"


class Country(Enum):
    ARGENTINA = "argentina"
    AUSTRALIA = "australia"
    AUSTRIA = "austria"
    BAHRAIN = "bahrain"
    BELGIUM = "belgium"
    BRAZIL = "brazil"
    CANADA = "canada"
    CHILE = "chile"
    CHINA = "china"
    COLOMBIA = "colombia"
    COSTARICA = "costa rica"
    CZECHREPUBLIC = "czech republic"
    DENMARK = "denmark"
    ECUADOR = "ecuador"
    EGYPT = "egypt"
    FINLAND = "finland"
    FRANCE = "france"
    GERMANY = "germany"
    GREECE = "greece"
    HONGKONG = "hong kong"
    HUNGARY = "hungary"
    INDIA = "india"
    INDONESIA = "indonesia"
    IRELAND = "ireland"
    ISRAEL = "israel"
    ITALY = "italy"
    JAPAN = "japan"
    KUWAIT = "kuwait"
    LUXEMBOURG = "luxembourg"
    MALAYSIA = "malaysia"
    MEXICO = "mexico"
    MOROCCO = "morocco"
    NETHERLANDS = "netherlands"
    NEWZEALAND = "new zealand"
    NIGERIA = "nigeria"
    NORWAY = "norway"
    OMAN = "oman"
    PAKISTAN = "pakistan"
    PANAMA = "panama"
    PERU = "peru"
    PHILIPPINES = "philippines"
    POLAND = "poland"
    PORTUGAL = "portugal"
    QATAR = "qatar"
    ROMANIA = "romania"
    SAUDIARABIA = "saudi arabia"
    SINGAPORE = "singapore"
    SOUTHAFRICA = "south africa"
    SOUTHKOREA = "south korea"
    SPAIN = "spain"
    SWEDEN = "sweden"
    SWITZERLAND = "switzerland"
    TAIWAN = "taiwan"
    THAILAND = "thailand"
    TURKEY = "türkiye"
    UKRAINE = "ukraine"
    UNITEDARABEMIRATES = "united arab emirates"
    UK = "uk"
    USA = "usa"
    URUGUAY = "uruguay"
    VENEZUELA = "venezuela"
    VIETNAM = "vietnam"

    @classmethod
    def _missing_(cls, value: object) -> Country | None:
        name = str(value).strip().lower()
        name = country_aliases.get(name, name)
        return next((country for country in cls if country.value == name), None)


country_aliases = {
    "czechia": "czech republic",
    "turkey": "türkiye",
    "uae": "united arab emirates",
    "united kingdom": "uk",
    "us": "usa",
    "united states": "usa",
}


class Location(BaseModel):
    country: Country | str | None = None
    city: str | None = None
    state: str | None = None

    def display_location(self) -> str:
        parts = [self.city, self.state]
        country = self.country
        if isinstance(country, str):
            text = country
            try:
                country = Country(text)
            except ValueError:
                parts.append(text)
        if isinstance(country, Country):
            name = country.value
            parts.append(name.upper() if name in ("usa", "uk") else name.title())
        return ", ".join(part for part in parts if part and part.strip())


class CompensationInterval(Enum):
    YEARLY = "yearly"
    MONTHLY = "monthly"
    WEEKLY = "weekly"
    DAILY = "daily"
    HOURLY = "hourly"


annual_factor = {"hourly": 2080, "daily": 260, "weekly": 52, "monthly": 12, "yearly": 1}


class Compensation(BaseModel):
    interval: CompensationInterval | None = None
    min_amount: float | None = None
    max_amount: float | None = None
    currency: str | None = None


class DescriptionFormat(Enum):
    MARKDOWN = "markdown"
    HTML = "html"
    PLAIN = "plain"


class JobPost(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    site: str | None = None
    job_url: str
    job_url_direct: str | None = None
    title: str
    company: str | None = None
    location: Location | None = None
    date_posted: date | None = None
    job_type: list[JobType] | None = None
    salary_source: str | None = None
    interval: CompensationInterval | None = None
    min_amount: float | None = None
    max_amount: float | None = None
    currency: str | None = None
    is_remote: bool | None = None
    job_level: str | None = None
    job_function: str | None = None
    listing_type: str | None = None
    emails: list[str] | None = None
    description: str | None = None
    company_industry: str | None = None
    company_url: str | None = None
    company_logo: str | None = None
    company_url_direct: str | None = None
    company_addresses: str | None = None
    company_num_employees: str | None = None
    company_revenue: str | None = None
    company_description: str | None = None
    skills: list[str] | None = None
    experience_range: str | None = None
    company_rating: float | None = None
    company_reviews_count: int | None = None
    vacancy_count: int | None = None
    work_from_home_type: str | None = None

    @model_serializer
    def _row(self) -> dict[str, object]:
        def text(value: object) -> object:
            if isinstance(value, Location):
                return value.display_location()
            if isinstance(value, list):
                return (
                    ", ".join(v.value if isinstance(v, Enum) else v for v in value)
                    or None
                )
            if isinstance(value, Enum):
                return str(value.value)
            return value

        row = {name: text(getattr(self, name)) for name in type(self).model_fields}
        has_pay = self.min_amount or self.max_amount
        row["salary_source"] = (
            (self.salary_source or "direct_data") if has_pay else None
        )
        return row

    def annualised(self) -> JobPost:
        if self.interval in (None, CompensationInterval.YEARLY):
            return self
        factor = annual_factor[self.interval.value]
        return self.model_copy(
            update={
                "interval": CompensationInterval.YEARLY,
                "min_amount": None
                if self.min_amount is None
                else round(self.min_amount * factor, 2),
                "max_amount": None
                if self.max_amount is None
                else round(self.max_amount * factor, 2),
            }
        )


class Site(Enum):
    LINKEDIN = "linkedin"
    NAUKRI = "naukri"
    INDEED = "indeed"

    @classmethod
    def _missing_(cls, value: object) -> Site | None:
        val_str = str(value).strip().lower()
        removed_sites = {
            "glassdoor": "Glassdoor integration has been removed. Supported sites: linkedin, naukri, indeed.",
            "zip_recruiter": "ZipRecruiter integration has been removed. Supported sites: linkedin, naukri, indeed.",
            "ziprecruiter": "ZipRecruiter integration has been removed. Supported sites: linkedin, naukri, indeed.",
            "google": "Google Jobs integration has been removed. Supported sites: linkedin, naukri, indeed.",
            "bayt": "Bayt integration has been removed. Supported sites: linkedin, naukri, indeed.",
            "bdjobs": "BDJobs integration has been removed. Supported sites: linkedin, naukri, indeed.",
            "hellowork": "HelloWork integration has been removed. Supported sites: linkedin, naukri, indeed.",
        }
        if val_str in removed_sites:
            raise ValueError(removed_sites[val_str])
        return None


class ScraperInput(BaseModel):
    site_name: list[Site] = Field(
        default_factory=lambda: [Site.LINKEDIN, Site.NAUKRI, Site.INDEED],
        min_length=1,
    )
    search_term: str | None = None
    google_search_term: str | None = None

    location: str | None = "Hyderabad, Telangana, India"
    country_indeed: Country = Country.INDIA
    distance: int | None = Field(None, ge=0)
    is_remote: bool = False
    job_type: JobType | None = None
    easy_apply: bool | None = None
    offset: int = Field(0, ge=0)
    fetch_description: bool = False
    linkedin_fetch_description: bool = False
    """Deprecated since 1.2.0: use fetch_description; will be removed in 2.0."""
    linkedin_company_ids: list[int] | None = None
    description_format: DescriptionFormat = DescriptionFormat.MARKDOWN

    results_wanted: int = Field(15, ge=1)
    hours_old: int | None = Field(None, ge=0)
    enforce_annual_salary: bool = False
    proxies: list[str] = []
    ca_cert: FilePath | None = None
    user_agent: str | None = None
    verbose: int = Field(1, ge=0, le=2)

    @field_validator("site_name", "proxies", mode="before")
    @classmethod
    def _one_or_several(cls, value: object) -> object:
        return [value] if isinstance(value, (str, Enum)) else value

    @model_validator(mode="after")
    def _merge_linkedin_fetch_description(self) -> ScraperInput:
        if self.linkedin_fetch_description:
            self.fetch_description = True
        return self


@dataclass
class ScrapeTelemetry:
    status_category: str = "ok"
    pages_retrieved: int = 0
    raw_records_collected: int = 0
    valid_records_extracted: int = 0
    rate_limited: bool = False
    auth_required: bool = False
    extraction_failed: bool = False
    last_status_code: int | None = None
    duration_seconds: float = 0.0
    missing_fields: dict[str, int] = field(default_factory=dict)
    error_message: str | None = None


class Scraper(ABC):
    def __init__(self) -> None:
        self.log = logging.getLogger(type(self).__module__)
        self.error: str | None = None
        self.warnings: list[str] = []
        self.telemetry = ScrapeTelemetry()

    def fail(self, message: str, status_category: str = "unavailable") -> None:
        self.log.error(message)
        self.error = message
        self.telemetry.status_category = status_category
        self.telemetry.error_message = message
        if status_category == "rate_limited":
            self.telemetry.rate_limited = True
        elif status_category == "auth_required":
            self.telemetry.auth_required = True
        elif status_category == "extraction_failed":
            self.telemetry.extraction_failed = True

    def warn(self, message: str) -> None:
        self.log.warning(message)
        self.warnings.append(message)

    @abstractmethod
    def scrape(self, scraper_input: ScraperInput) -> list[JobPost]: ...
