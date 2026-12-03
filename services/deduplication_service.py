from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from services.validation_service import canonicalize_title, normalize_text


def _primary_city(location: str | None) -> str:
    norm = normalize_text(location)
    if not norm:
        return ""
    if "bangalore" in norm or "bengaluru" in norm:
        return "bengaluru"
    if "hyderabad" in norm or "secunderabad" in norm:
        return "hyderabad"
    if "gurugram" in norm or "gurgaon" in norm:
        return "gurugram"
    return norm.split()[0]


def generate_vacancy_key(
    company: str | None, title: str | None, location: str | None
) -> str:
    """Generate canonical cross-board vacancy key for same role at same company & city."""
    norm_comp = normalize_text(company)
    # Strip common Indian/corporate entity suffixes for cross-board company matching
    norm_comp = re.sub(
        r"\b(?:pvt|private|ltd|limited|inc|corp|corporation|india|technologies|solutions)\b$",
        "",
        norm_comp,
    ).strip() or normalize_text(company)
    norm_title = canonicalize_title(title)
    city = _primary_city(location)
    return f"{norm_comp}|{norm_title}|{city}"


def text_jaccard_similarity(text_a: str | None, text_b: str | None) -> float | None:
    if not text_a or not text_b:
        return None
    if len(text_a.strip()) < 80 or len(text_b.strip()) < 80:
        return None
    tokens_a = {w for w in normalize_text(text_a).split() if len(w) > 2}
    tokens_b = {w for w in normalize_text(text_b).split() if len(w) > 2}
    if not tokens_a or not tokens_b:
        return None
    inter = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return inter / union if union else 0.0


def _experience_compatible(
    min_a: float | None,
    max_a: float | None,
    min_b: float | None,
    max_b: float | None,
) -> bool:
    if min_a is None or min_b is None:
        return True
    if abs(min_a - min_b) >= 2.0:
        return False
    if max_a is not None and max_b is not None and (max_a < min_b or max_b < min_a):
        return False
    return True


@dataclass
class DuplicateMatch:
    matched_job_id: str | None
    confidence: float
    match_type: str  # exact_id | clean_url | requisition_id | vacancy_key | none
    reason: str


def find_existing_duplicate(
    cursor: sqlite3.Cursor,
    rec: dict[str, Any],
    min_confidence: float = 0.78,
) -> DuplicateMatch:
    """
    Multi-signal cross-platform duplicate detection.
    Preserves ambiguous matches separately instead of blindly merging.
    """
    job_id = str(rec.get("id") or "")
    site = str(rec.get("site") or "")
    source_job_id = str(rec.get("source_job_id") or "")
    clean_url = str(rec.get("clean_url") or "")
    req_id = rec.get("requisition_id")
    norm_comp = str(rec.get("norm_company") or "")
    vac_key = generate_vacancy_key(
        rec.get("company"), rec.get("title"), rec.get("location")
    )

    # 1. Exact ID or source_job_id on same site
    if job_id or (site and source_job_id):
        row = cursor.execute(
            """
            SELECT id FROM jobs
            WHERE id = ? OR (site = ? AND source_job_id = ? AND source_job_id != '')
            """,
            (job_id, site, source_job_id),
        ).fetchone()
        if row:
            return DuplicateMatch(row["id"], 1.0, "exact_id", "Same platform job ID")

    # 2. Exact clean canonical URL
    if clean_url:
        row = cursor.execute(
            "SELECT id FROM jobs WHERE clean_url = ? AND clean_url != ''",
            (clean_url,),
        ).fetchone()
        if row:
            return DuplicateMatch(row["id"], 0.98, "clean_url", "Canonical URL match")

    # 3. Requisition ID + company match
    if req_id and norm_comp:
        row = cursor.execute(
            "SELECT id FROM jobs WHERE requisition_id = ? AND norm_company = ?",
            (req_id, norm_comp),
        ).fetchone()
        if row:
            return DuplicateMatch(
                row["id"], 0.95, "requisition_id", f"Matching requisition ID {req_id}"
            )

    # 4. Cross-platform vacancy key with compatibility & similarity checks
    if vac_key and vac_key != "||" and norm_comp:
        candidates = cursor.execute(
            """
            SELECT id, site, location, description, min_experience_years, max_experience_years, requisition_id
            FROM jobs
            WHERE vacancy_key = ?
            """,
            (vac_key,),
        ).fetchall()

        for cand in candidates:
            # If both have different explicit requisition IDs, do NOT merge
            if req_id and cand["requisition_id"] and req_id != cand["requisition_id"]:
                continue

            # Check experience compatibility
            if not _experience_compatible(
                rec.get("min_experience_years"),
                rec.get("max_experience_years"),
                cand["min_experience_years"],
                cand["max_experience_years"],
            ):
                continue

            confidence = 0.85
            sim = text_jaccard_similarity(rec.get("description"), cand["description"])
            if sim is not None:
                if sim < 0.22:
                    # Distinct job descriptions despite same company + title + city
                    continue
                confidence = min(0.97, 0.78 + sim * 0.22)

            if confidence >= min_confidence:
                return DuplicateMatch(
                    cand["id"],
                    round(confidence, 3),
                    "vacancy_key",
                    f"Cross-platform match on company/title/city (confidence {confidence:.2f})",
                )

    return DuplicateMatch(None, 0.0, "none", "Unique vacancy")
