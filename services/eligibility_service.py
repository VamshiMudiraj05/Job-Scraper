from __future__ import annotations

import re
from dataclasses import dataclass

from services.validation_service import normalize_text

CONFIRMED_FRESHER_PHRASES = (
    "freshers can apply",
    "fresher can apply",
    "open to freshers",
    "freshers welcome",
    "fresher",
    "freshers",
    "no prior experience required",
    "no prior experience needed",
    "no experience required",
    "entry level",
    "entry-level",
    "graduate engineer trainee",
    "engineer trainee",
    "software engineer trainee",
    "programmer analyst trainee",
    "technical trainee",
    "graduate software engineer",
    "campus hire",
    "university graduate",
    "internship",
    "intern",
    "apprentice",
    "apprenticeship",
)

LIKELY_FRESHER_PHRASES = (
    "associate software engineer",
    "associate engineer",
    "associate developer",
    "associate data scientist",
    "associate data analyst",
    "associate data engineer",
    "associate ai engineer",
    "associate test engineer",
    "junior software engineer",
    "junior developer",
    "junior engineer",
    "junior java developer",
    "junior python developer",
    "junior backend developer",
    "junior frontend developer",
    "junior full stack developer",
    "junior data analyst",
    "junior data scientist",
    "junior ai engineer",
    "junior ml engineer",
    "junior qa engineer",
    "sde 1",
    "sde i",
    "sde-1",
    "sde-i",
    "sde1",
    "software engineer 1",
    "software engineer i",
    "level 1",
)

SENIOR_TITLE_PATTERNS = (
    r"\bsenior\b",
    r"\bsr\.?\b",
    r"\blead\b",
    r"\bprincipal\b",
    r"\bstaff\b",
    r"\barchitect\b",
    r"\bengineering\s+manager\b",
    r"\bmanager\b",
    r"\bdirector\b",
    r"\bvp\b",
    r"\bvice\s+president\b",
    r"\bhead\s+of\b",
    r"\bsde\s*(?:ii|iii|2|3)\b",
    r"\btech\s+lead\b",
    r"\bteam\s+lead\b",
)

SOFT_EXPERIENCE_EXCEPTIONS = (
    "preferred but not mandatory",
    "preferred, not mandatory",
    "preferred not required",
    "experience is a plus",
    "experience is a bonus",
    "nice to have",
    "good to have",
)


@dataclass
class EligibilityAssessment:
    status: str  # eligible | likely_eligible | needs_review | not_eligible
    legacy_category: str  # confirmed | likely | unknown | experienced
    min_experience_years: float | None
    max_experience_years: float | None
    is_mandatory_experience: bool
    graduation_years: list[int]
    explanation: str
    missing_info_warning: str | None = None


def extract_experience_bounds(
    title: str | None,
    description: str | None,
    experience_range: str | None,
) -> tuple[float | None, float | None, bool, str | None]:
    """
    Extract (min_years, max_years, is_mandatory, evidence_snippet).
    Never invents missing bounds; returns (None, None, False, None) if unstated.
    """
    sources = [
        ("experience_range", experience_range or ""),
        ("title", title or ""),
        ("description", (description or "")[:3500]),
    ]

    for src_name, text in sources:
        if not text:
            continue
        low = text.lower()

        # Explicit zero-experience statements
        if any(
            p in low
            for p in (
                "freshers can apply",
                "fresher can apply",
                "no prior experience",
                "no experience required",
                "0 years experience",
            )
        ):
            return 0.0, 1.0, True, f"{src_name}: explicit fresher / no prior experience"

        # Range like "0-1 year", "0 - 2 yrs", "1 to 3 years"
        m_range = re.search(
            r"\b(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*(?:\+?\s*)?(?:years?|yrs?)\b",
            low,
        )
        if not m_range and src_name == "experience_range":
            m_range = re.search(r"\b(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\b", low)
        if m_range:
            mn, mx = float(m_range.group(1)), float(m_range.group(2))
            if mn <= mx <= 30:
                snippet = low[max(0, m_range.start() - 25) : m_range.end() + 40]
                is_soft = any(exc in snippet for exc in SOFT_EXPERIENCE_EXCEPTIONS)
                return mn, mx, not is_soft, f"{src_name}: '{m_range.group(0)}'"

        # "up to 2 years" / "max 2 years"
        m_upto = re.search(
            r"\b(?:up\s*to|upto|max(?:imum)?)\s*(\d{1,2})\s*(?:years?|yrs?)\b", low
        )
        if m_upto:
            mx = float(m_upto.group(1))
            if mx <= 30:
                return 0.0, mx, True, f"{src_name}: '{m_upto.group(0)}'"

        # "minimum 3 years", "at least 2 years", "3+ years"
        m_min = re.search(
            r"\b(?:minimum|min\.?|at\s*least)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b",
            low,
        )
        if not m_min:
            m_min = re.search(
                r"\b(\d{1,2})\s*\+\s*(?:years?|yrs?)(?:\s+of\s+(?:professional|relevant|industry|software|hands[- ]on)\s+experience)?\b",
                low,
            )
        if m_min:
            mn = float(m_min.group(1))
            if mn <= 30:
                snippet = low[max(0, m_min.start() - 25) : m_min.end() + 45]
                is_soft = any(exc in snippet for exc in SOFT_EXPERIENCE_EXCEPTIONS)
                return mn, None, not is_soft, f"{src_name}: '{m_min.group(0)}'"

    return None, None, False, None


def extract_graduation_years(text: str | None) -> list[int]:
    if not text:
        return []
    matches = re.findall(
        r"(?:batch|class\s+of|graduat(?:e|ing|ion)|pass\s*out)\D{0,20}\b(202[0-9])\b|\b(202[0-9])\s*(?:batch|passout|pass\s*out|graduates?)",
        text,
        re.I,
    )
    years = sorted({int(a or b) for a, b in matches if (a or b)})
    return years


def assess_candidate_eligibility(
    title: str | None,
    description: str | None = None,
    experience_range: str | None = None,
    job_type: str | None = None,
    candidate_experience_years: float = 0.5,
    candidate_graduation_year: int | None = None,
) -> EligibilityAssessment:
    """
    Evaluate true eligibility against candidate experience and graduation year.
    Never trusts platform label blindly and never fabricates missing experience.
    """
    t_raw = (title or "").strip()
    t_norm = f" {normalize_text(t_raw)} "
    d_norm = f" {normalize_text((description or '')[:3500])} "
    job_type_low = str(job_type or "").lower()

    grad_years = extract_graduation_years(f"{t_raw} {description or ''}")
    min_exp, max_exp, is_mandatory, evidence = extract_experience_bounds(
        title, description, experience_range
    )

    # 1. Explicit senior / leadership titles (guard against false matches like 'lead generation')
    for pat in SENIOR_TITLE_PATTERNS:
        if re.search(pat, t_raw, re.I) and "lead generation" not in t_norm:
            return EligibilityAssessment(
                status="not_eligible",
                legacy_category="experienced",
                min_experience_years=min_exp,
                max_experience_years=max_exp,
                is_mandatory_experience=True,
                graduation_years=grad_years,
                explanation=f"Seniority exclusion: title '{t_raw}' indicates a senior/leadership role.",
            )

    # 2. Graduation year restriction check if explicitly stated
    if (
        grad_years
        and candidate_graduation_year
        and candidate_graduation_year not in grad_years
    ):
        # Only reject if job explicitly restricts to earlier/different batches
        if (
            max(grad_years) < candidate_graduation_year
            or min(grad_years) > candidate_graduation_year
        ):
            return EligibilityAssessment(
                status="not_eligible",
                legacy_category="experienced",
                min_experience_years=min_exp,
                max_experience_years=max_exp,
                is_mandatory_experience=True,
                graduation_years=grad_years,
                explanation=f"Graduation batch restriction ({', '.join(map(str, grad_years))}) does not match candidate year {candidate_graduation_year}.",
            )

    # 3. Evaluate extracted mandatory experience bounds vs candidate experience
    # Strictly exclude mandatory min >= 3 years, or mandatory min >= 2 years with explicit minimum/plus/professional phrasing
    has_strict_min_phrase = bool(
        evidence
        and any(tok in evidence.lower() for tok in ("+", "minimum", "min", "at least"))
    )
    if min_exp is not None:
        if is_mandatory and (
            min_exp >= 3.0
            or (
                min_exp > max(1.0, candidate_experience_years + 0.5)
                and has_strict_min_phrase
            )
            or (min_exp - candidate_experience_years >= 2.0)
        ):
            return EligibilityAssessment(
                status="not_eligible",
                legacy_category="experienced",
                min_experience_years=min_exp,
                max_experience_years=max_exp,
                is_mandatory_experience=True,
                graduation_years=grad_years,
                explanation=f"Requires minimum {min_exp:g} years experience ({evidence}), exceeding candidate experience ({candidate_experience_years:g} yrs).",
            )
        if not is_mandatory and min_exp >= 2.0:
            return EligibilityAssessment(
                status="likely_eligible",
                legacy_category="likely",
                min_experience_years=min_exp,
                max_experience_years=max_exp,
                is_mandatory_experience=False,
                graduation_years=grad_years,
                explanation=f"Mentions {min_exp:g}+ yrs as preferred/non-mandatory ({evidence}); suitable to review.",
            )
        if min_exp <= candidate_experience_years + 0.5:
            if min_exp == 0 or (max_exp is not None and max_exp <= 2.0):
                return EligibilityAssessment(
                    status="eligible",
                    legacy_category="confirmed",
                    min_experience_years=min_exp,
                    max_experience_years=max_exp,
                    is_mandatory_experience=is_mandatory,
                    graduation_years=grad_years,
                    explanation=f"Matches candidate experience ({evidence}).",
                )
            return EligibilityAssessment(
                status="likely_eligible",
                legacy_category="likely",
                min_experience_years=min_exp,
                max_experience_years=max_exp,
                is_mandatory_experience=is_mandatory,
                graduation_years=grad_years,
                explanation=f"Borderline entry-level experience ({evidence}); compatible with 0-1 yr profile.",
            )
        # Borderline 2-4 yrs range without strict 'minimum/at least/+' -> needs manual review
        return EligibilityAssessment(
            status="needs_review",
            legacy_category="unknown",
            min_experience_years=min_exp,
            max_experience_years=max_exp,
            is_mandatory_experience=is_mandatory,
            graduation_years=grad_years,
            explanation=f"Borderline experience range ({evidence}) for {candidate_experience_years:g} yr profile; manual review recommended.",
        )

    # 4. Internship / Fresher / Trainee keywords in title, job_type, or description
    if "internship" in job_type_low:
        return EligibilityAssessment(
            status="eligible",
            legacy_category="confirmed",
            min_experience_years=0.0,
            max_experience_years=1.0,
            is_mandatory_experience=True,
            graduation_years=grad_years,
            explanation="Internship opportunity suitable for freshers/students.",
        )

    for phrase in CONFIRMED_FRESHER_PHRASES:
        norm_p = normalize_text(phrase)
        if f" {norm_p} " in t_norm or f" {norm_p} " in d_norm:
            return EligibilityAssessment(
                status="eligible",
                legacy_category="confirmed",
                min_experience_years=min_exp,
                max_experience_years=max_exp,
                is_mandatory_experience=False,
                graduation_years=grad_years,
                explanation=f"Confirmed fresher/entry-level signal ('{phrase}').",
            )

    # 5. Likely fresher signals (Associate, Junior, SDE I)
    for phrase in LIKELY_FRESHER_PHRASES:
        norm_p = normalize_text(phrase)
        if f" {norm_p} " in t_norm:
            warning = (
                "Experience years not explicitly specified; verify job description before applying."
                if not description
                else None
            )
            return EligibilityAssessment(
                status="likely_eligible",
                legacy_category="likely",
                min_experience_years=min_exp,
                max_experience_years=max_exp,
                is_mandatory_experience=False,
                graduation_years=grad_years,
                explanation=f"Entry-level/junior title signal ('{phrase}') with no conflicting experience requirement.",
                missing_info_warning=warning,
            )

    # 6. Unknown / unestablished experience
    return EligibilityAssessment(
        status="needs_review",
        legacy_category="unknown",
        min_experience_years=None,
        max_experience_years=None,
        is_mandatory_experience=False,
        graduation_years=grad_years,
        explanation="Experience requirement could not be established from available fields; manual review recommended.",
        missing_info_warning="Experience requirement missing from listing metadata.",
    )
