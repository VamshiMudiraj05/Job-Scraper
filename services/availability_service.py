from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup

from jobspy.model import DescriptionFormat
from jobspy.naukri.constant import job_page_headers
from jobspy.naukri.util import generate_nkparam
from jobspy.util import description_fields

CLOSED_PHRASES = (
    "no longer accepting applications",
    "this job is no longer available",
    "job has expired",
    "job is closed",
    "posting has expired",
    "position has been filled",
    "applications are closed",
    "we couldn't find that job",
    "this job has been removed",
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def verify_and_fetch_job_details(
    job_row: dict[str, Any],
    timeout: int = 12,
) -> dict[str, Any]:
    """
    On-demand job detail retrieval & availability check.
    Never marks a listing expired on 429/network error (returns verification_failed).
    Never fabricates placeholder descriptions.
    """
    site = str(job_row.get("site") or "").lower()
    job_url = str(job_row.get("job_url") or "")
    source_job_id = str(job_row.get("source_job_id") or "")
    now_iso = datetime.now(timezone.utc).isoformat()

    if not job_url:
        return {
            "availability_status": "unknown",
            "last_verified_at": now_iso,
            "description": job_row.get("description"),
            "message": "Missing job URL",
        }

    try:
        if site == "naukri" and source_job_id:
            resp = requests.get(
                f"https://www.naukri.com/jobapi/v4/job/{source_job_id}",
                headers=job_page_headers | {"nkparam": generate_nkparam(source_job_id)},
                timeout=timeout,
            )
            if resp.status_code in (406, 429, 403):
                return {
                    "availability_status": "verification_failed",
                    "last_verified_at": now_iso,
                    "description": job_row.get("description"),
                    "message": f"Naukri verification throttled (HTTP {resp.status_code})",
                }
            if resp.status_code in (404, 410):
                return {
                    "availability_status": "expired",
                    "last_verified_at": now_iso,
                    "description": job_row.get("description"),
                    "message": f"Naukri listing returned HTTP {resp.status_code}",
                }
            if resp.status_code == 200:
                payload = resp.json().get("jobDetails") or {}
                desc_html = payload.get("description")
                fields = description_fields(desc_html, DescriptionFormat.MARKDOWN)
                desc_text = fields.get("description") or job_row.get("description")
                lowered = str(desc_text or "").lower()
                if any(p in lowered for p in CLOSED_PHRASES):
                    status = "closed"
                elif desc_text:
                    status = "active"
                else:
                    status = "unknown"
                return {
                    "availability_status": status,
                    "last_verified_at": now_iso,
                    "description": desc_text,
                    "message": "Verified via Naukri job API",
                }

        resp = requests.get(
            job_url, headers=HEADERS, timeout=timeout, allow_redirects=True
        )
        if resp.status_code in (429, 403, 406, 500, 502, 503, 504):
            return {
                "availability_status": "verification_failed",
                "last_verified_at": now_iso,
                "description": job_row.get("description"),
                "message": f"Verification blocked/throttled (HTTP {resp.status_code})",
            }
        if resp.status_code in (404, 410):
            return {
                "availability_status": "expired",
                "last_verified_at": now_iso,
                "description": job_row.get("description"),
                "message": f"Listing returned HTTP {resp.status_code}",
            }

        soup = BeautifulSoup(resp.text, "html.parser")
        page_text = soup.get_text(" ", strip=True).lower()

        if "authwall" in resp.url.lower() or "sign in" in (
            soup.title.string.lower() if soup.title and soup.title.string else ""
        ):
            return {
                "availability_status": "verification_failed",
                "last_verified_at": now_iso,
                "description": job_row.get("description"),
                "message": "Platform requested authentication to view job page",
            }

        if any(phrase in page_text for phrase in CLOSED_PHRASES):
            return {
                "availability_status": "closed",
                "last_verified_at": now_iso,
                "description": job_row.get("description"),
                "message": "Listing indicates applications are closed",
            }

        extracted_desc = job_row.get("description")
        if site == "linkedin":
            markup = soup.find("div", class_="show-more-less-html__markup")
            if markup:
                extracted_desc = (
                    description_fields(
                        markup.prettify(formatter="html"), DescriptionFormat.MARKDOWN
                    ).get("description")
                    or extracted_desc
                )
        elif site == "indeed":
            desc_div = soup.find("div", id="jobDescriptionText")
            if desc_div:
                extracted_desc = (
                    description_fields(
                        desc_div.prettify(formatter="html"), DescriptionFormat.MARKDOWN
                    ).get("description")
                    or extracted_desc
                )

        # Do NOT mark active merely because HTTP 200: require job content presence
        has_job_content = bool(extracted_desc or soup.find("h1") or soup.find("title"))
        status = "active" if has_job_content else "unknown"
        return {
            "availability_status": status,
            "last_verified_at": now_iso,
            "description": extracted_desc,
            "message": "Verified job page content",
        }
    except (requests.RequestException, TimeoutError, ConnectionError) as e:
        return {
            "availability_status": "verification_failed",
            "last_verified_at": now_iso,
            "description": job_row.get("description"),
            "message": f"Network error during verification: {e}",
        }
