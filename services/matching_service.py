from __future__ import annotations

import re
from datetime import date
from typing import Any

from services.config_service import (
    get_default_preferences,
    get_default_profile,
    get_default_weights,
)
from services.eligibility_service import assess_candidate_eligibility
from services.validation_service import (
    canonicalize_title,
    extract_skills_from_text,
    normalize_text,
)

NON_TECH_EXCLUSIONS = (
    "sales",
    "sales engineer",
    "presales",
    "pre-sales",
    "business development",
    "bde",
    "bda",
    "inside sales",
    "telemarketing",
    "lead generation",
    "account manager",
    "digital marketing",
    "marketing executive",
    "seo specialist",
    "content writer",
    "copywriter",
    "media buyer",
    "public relations",
    "customer support",
    "customer care",
    "customer service",
    "technical support",
    "it support",
    "helpdesk",
    "service desk",
    "desktop support",
    "desktop engineer",
    "bpo",
    "call center",
    "voice process",
    "non voice process",
    "telecaller",
    "operations executive",
    "operations associate",
    "back office",
    "admin executive",
    "hr executive",
    "recruiter",
    "talent acquisition",
    "human resources",
    "payroll",
    "data entry",
    "data entry operator",
    "computer operator",
    "typing",
    "typist",
    "accountant",
    "chartered accountant",
    "bookkeeper",
    "audit associate",
    "tax consultant",
    "compliance analyst",
    "kyc analyst",
    "kyc associate",
    "anti money laundering analyst",
    "anti money laundering associate",
    "anti-money laundering analyst",
    "procurement analyst",
    "supply chain analyst",
    "equity research",
    "claims analyst",
    "civil engineer",
    "mechanical engineer",
    "electrical engineer",
    "structural engineer",
    "chemical engineer",
    "hardware engineer",
    "hardware technician",
    "cctv technician",
    "network technician",
    "store manager",
    "branch manager",
    "relationship manager",
    "office manager",
)

APPROVED_CORE_ROLES = {
    "software engineer",
    "associate software engineer",
    "junior software engineer",
    "software developer",
    "associate software developer",
    "software development engineer",
    "software development engineer 1",
    "application developer",
    "application engineer",
    "graduate software engineer",
    "graduate engineer trainee",
    "software engineer trainee",
    "engineer trainee",
    "programmer analyst trainee",
    "technical trainee",
    "entry level software engineer",
    "java developer",
    "junior java developer",
    "java backend developer",
    "java full stack developer",
    "spring boot developer",
    "associate java developer",
    "full stack developer",
    "junior full stack developer",
    "mern stack developer",
    "full stack engineer",
    "python full stack developer",
    "backend developer",
    "backend engineer",
    "junior backend developer",
    "api developer",
    "node js developer",
    "frontend developer",
    "react developer",
    "junior frontend developer",
    "ui developer",
    "web developer",
    "frontend engineer",
    "python developer",
    "junior python developer",
    "python backend developer",
    "ai engineer",
    "junior ai engineer",
    "associate ai engineer",
    "ai developer",
    "generative ai engineer",
    "ai agent developer",
    "ai agent engineer",
    "llm engineer",
    "applied ai engineer",
    "ai application developer",
    "ai software engineer",
    "machine learning engineer",
    "junior ml engineer",
    "junior machine learning engineer",
    "ai ml engineer",
    "data scientist",
    "associate data scientist",
    "junior data scientist",
    "data science associate",
    "data engineer",
    "associate data engineer",
    "junior data engineer",
    "big data engineer",
    "analytics engineer",
    "nlp engineer",
    "deep learning engineer",
    "mlops engineer",
    "applied machine learning engineer",
    "aml engineer",
    "associate aml engineer",
    "junior aml engineer",
    "data analyst",
    "junior data analyst",
    "associate data analyst",
    "business data analyst",
    "business intelligence analyst",
    "analytics associate",
    "software test engineer",
    "qa engineer",
    "junior qa engineer",
    "associate test engineer",
    "software testing engineer",
}

DOMAIN_RICH_TERMS = (
    "java",
    "spring boot",
    "python",
    "javascript",
    "react",
    "rest api",
    "microservices",
    "sql",
    "mysql",
    "mongodb",
    "docker",
    "kubernetes",
    "git",
    "machine learning",
    "deep learning",
    "generative ai",
    "llm",
    "ai agent",
    "data pipeline",
    "etl",
    "testing",
    "automation",
    "backend",
    "frontend",
    "full stack",
    "software development",
    "algorithms",
    "data structures",
)


def disambiguate_aml_role(title: str, description: str | None) -> tuple[bool, str]:
    """
    Determine whether 'AML' in title means Anti-Money Laundering (exclude)
    or Applied Machine Learning (include).
    """
    t_tokens = normalize_text(title).split()
    if "aml" not in t_tokens:
        return True, "not_aml"

    desc = normalize_text(description or "")
    aml_finance_indicators = (
        "anti money laundering",
        "anti-money laundering",
        "kyc",
        "transaction monitoring",
        "financial crime",
        "suspicious activity",
        "sanctions",
        "compliance reporting",
        "regulatory compliance",
        "bank secrecy act",
        "bsa",
        "due diligence",
        "cdd",
        "edd",
        "fraud monitoring",
        "customer due diligence",
    )
    for ind in aml_finance_indicators:
        if ind in desc:
            return (
                False,
                f"AML role identified as Anti-Money Laundering financial compliance ({ind})",
            )

    aml_tech_indicators = (
        "applied machine learning",
        "machine learning",
        "deep learning",
        "model training",
        "pytorch",
        "tensorflow",
        "python",
        "neural network",
        "algorithms",
        "scikit",
        "nlp",
        "feature engineering",
        "mlops",
        "data science",
    )
    for ind in aml_tech_indicators:
        if ind in desc:
            return (
                True,
                f"AML role identified as Applied Machine Learning engineering ({ind})",
            )

    return (
        False,
        "AML role lacks confirmed Applied Machine Learning engineering responsibilities",
    )


def _skill_matches(
    candidate_skill: str, job_skills_set: set[str], full_text: str
) -> bool:
    cand_low = candidate_skill.lower().strip()
    if cand_low in job_skills_set:
        return True
    # Check normalized alias boundary match
    aliases = {cand_low, cand_low.replace(".js", ""), cand_low.replace(".", "")}
    for alias in aliases:
        if alias and re.search(
            rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", full_text
        ):
            return True
    return False


def score_job(
    job: dict[str, Any],
    profile: dict[str, Any] | None = None,
    preferences: dict[str, Any] | None = None,
    weights: dict[str, int] | None = None,
) -> dict[str, Any]:
    """
    Deterministic explainable 0-100 job matching engine.
    Default weights:
      - title_relevance: 25
      - experience_compatibility: 25
      - technical_skills: 25
      - location_compatibility: 10
      - description_relevance: 10
      - freshness: 5
    Mandatory eligibility gate: incompatible experience prevents recommendation.
    """
    prof = profile or get_default_profile()
    prefs = preferences or get_default_preferences()
    w = weights or get_default_weights()
    total_weight = sum(w.values()) or 100

    title = str(job.get("title") or "").strip()
    company = str(job.get("company") or "").strip()
    desc = str(job.get("description") or "")
    exp_range = str(job.get("experience_range") or "")
    loc = str(job.get("location") or "")
    date_posted_raw = job.get("date_posted")
    is_remote = (
        bool(job.get("is_remote"))
        or str(job.get("work_mode") or "").lower() == "remote"
    )

    norm_title = normalize_text(title)
    canon_title = canonicalize_title(title)
    t_spaced = f" {norm_title} "
    reasons: list[str] = []
    exclusion_reasons: list[str] = []
    missing_warnings: list[str] = []
    is_rejected = False

    # User-configured exclusions
    excl_companies = [
        normalize_text(c) for c in prefs.get("excluded_companies", []) if c
    ]
    excl_titles = [normalize_text(t) for t in prefs.get("excluded_titles", []) if t]
    excl_keywords = [normalize_text(k) for k in prefs.get("excluded_keywords", []) if k]

    if company and any(c and c in normalize_text(company) for c in excl_companies):
        is_rejected = True
        exclusion_reasons.append(
            f"Company '{company}' is in user excluded companies list"
        )

    if any(et and et == norm_title for et in excl_titles):
        is_rejected = True
        exclusion_reasons.append(f"Title '{title}' is in user excluded titles list")

    combined_excl_text = f" {norm_title} {normalize_text(desc[:1000])} "
    for ek in excl_keywords:
        if ek and f" {ek} " in t_spaced:
            is_rejected = True
            exclusion_reasons.append(f"Matches excluded keyword '{ek}' in title")
            break
        elif (
            ek
            and ek in ("telecaller", "bpo", "cold calling")
            and f" {ek} " in combined_excl_text
        ):
            is_rejected = True
            exclusion_reasons.append(f"Matches excluded keyword '{ek}'")
            break

    # 1. Non-technical & false-positive domain check + Title Relevance (25 pts)
    title_max = int(w.get("title_relevance", 25))
    title_score = 0

    for excl in NON_TECH_EXCLUSIONS:
        if re.search(rf"(?<![a-z0-9]){re.escape(excl)}(?![a-z0-9])", norm_title):
            is_rejected = True
            exclusion_reasons.append(f"Excluded non-target role: '{excl}'")
            break

    if not is_rejected and "aml" in norm_title.split():
        aml_allowed, aml_msg = disambiguate_aml_role(title, desc)
        if not aml_allowed:
            is_rejected = True
            exclusion_reasons.append(aml_msg)

    if not is_rejected:
        target_roles_canon = {
            canonicalize_title(r) for r in prefs.get("target_roles", []) if r
        }
        all_approved = APPROVED_CORE_ROLES | target_roles_canon
        exact_target = canon_title in all_approved or any(
            t in canon_title for t in all_approved
        )
        if exact_target:
            title_score = title_max
            reasons.append(
                f"Strong target role title match ({title_score}/{title_max})"
            )
        else:
            tech_role_words = (
                "developer",
                "engineer",
                "scientist",
                "analyst",
                "programmer",
                "tester",
                "qa",
                "sde",
                "trainee",
            )
            tech_domains = (
                "software",
                "java",
                "python",
                "react",
                "node",
                "mern",
                "spring",
                "backend",
                "frontend",
                "full stack",
                "fullstack",
                "web",
                "api",
                "data",
                "ai",
                "ml",
                "llm",
                "generative",
                "test",
                "qa",
                "cloud",
                "devops",
            )
            has_role = any(rw in canon_title for rw in tech_role_words)
            has_dom = any(dm in canon_title for dm in tech_domains)
            if has_role and has_dom:
                title_score = round(title_max * 0.85)
                reasons.append(
                    f"Closely aligned technical role ({title_score}/{title_max})"
                )
            elif has_role:
                title_score = round(title_max * 0.55)
                reasons.append(
                    f"General technical role title ({title_score}/{title_max})"
                )
            else:
                is_rejected = True
                exclusion_reasons.append(
                    f"Title '{title}' does not indicate software, data, AI, or QA engineering"
                )

    # 2. Experience Compatibility & Mandatory Eligibility Gate (25 pts)
    exp_max = int(w.get("experience_compatibility", 25))
    cand_exp = float(prof.get("experience_years", 0.5) or 0.5)
    cand_grad = prof.get("graduation_year")
    elig = assess_candidate_eligibility(
        title=title,
        description=desc,
        experience_range=exp_range,
        job_type=str(job.get("employment_type") or job.get("job_type") or ""),
        candidate_experience_years=cand_exp,
        candidate_graduation_year=int(cand_grad) if cand_grad else None,
    )
    if elig.missing_info_warning:
        missing_warnings.append(elig.missing_info_warning)

    if elig.status == "not_eligible":
        exp_score = 0
        is_rejected = True
        exclusion_reasons.append(elig.explanation)
    elif elig.status == "eligible":
        exp_score = exp_max
        reasons.append(
            f"Eligible experience match ({exp_score}/{exp_max}): {elig.explanation}"
        )
    elif elig.status == "likely_eligible":
        exp_score = round(exp_max * 0.84)
        reasons.append(f"Likely eligible ({exp_score}/{exp_max}): {elig.explanation}")
    else:  # needs_review — do NOT penalize missing metadata harshly
        exp_score = round(exp_max * 0.68)
        reasons.append(
            f"Needs manual review ({exp_score}/{exp_max}): {elig.explanation}"
        )

    # 3. Technical Skills Match (25 pts)
    skills_max = int(w.get("technical_skills", 25))
    cand_skills = [str(s).strip() for s in (prof.get("skills") or []) if str(s).strip()]
    req_skills, pref_skills = extract_skills_from_text(title, desc, job.get("skills"))
    all_job_skills = req_skills + [s for s in pref_skills if s not in req_skills]
    job_skills_lower = {s.lower() for s in all_job_skills}
    full_text = (
        f" {norm_title} {desc[:3000].lower()} {str(job.get('skills') or '').lower()} "
    )

    matching_skills = [
        s for s in cand_skills if _skill_matches(s, job_skills_lower, full_text)
    ]
    cand_lower = {s.lower() for s in cand_skills}
    missing_required = [
        s
        for s in req_skills
        if s.lower() not in cand_lower
        and not any(s.lower() in c or c in s.lower() for c in cand_lower)
    ]
    missing_preferred = [
        s
        for s in pref_skills
        if s.lower() not in cand_lower
        and not any(s.lower() in c or c in s.lower() for c in cand_lower)
    ]

    if not all_job_skills and not desc:
        # Missing description/skills metadata: neutral score + warning instead of harsh penalty
        skills_score = round(skills_max * 0.60)
        missing_warnings.append(
            "Job skills and description were not provided by source."
        )
        reasons.append(
            f"Skills unverified due to missing listing details ({skills_score}/{skills_max})"
        )
    elif len(matching_skills) >= 4:
        skills_score = skills_max
        reasons.append(
            f"Strong skills overlap ({', '.join(matching_skills[:4])}) ({skills_score}/{skills_max})"
        )
    elif len(matching_skills) >= 2:
        skills_score = round(skills_max * 0.80)
        reasons.append(
            f"Good skills overlap ({', '.join(matching_skills)}) ({skills_score}/{skills_max})"
        )
    elif len(matching_skills) == 1:
        skills_score = round(skills_max * 0.60)
        reasons.append(
            f"Partial skills match ({matching_skills[0]}) ({skills_score}/{skills_max})"
        )
    elif all_job_skills:
        # Check domain-adjacent skills (e.g. Python/Generative AI/AI Agents vs PyTorch/Machine Learning)
        ai_ml_cluster = {
            "pytorch",
            "tensorflow",
            "scikit-learn",
            "machine learning",
            "deep learning",
            "nlp",
            "llm",
            "generative ai",
            "ai agents",
            "python",
        }
        cand_ai = any(c in ai_ml_cluster for c in cand_lower)
        job_ai = any(j in ai_ml_cluster for j in job_skills_lower)
        if cand_ai and job_ai:
            skills_score = round(skills_max * 0.44)
            reasons.append(
                f"Adjacent AI/Python skill ecosystem ({', '.join(all_job_skills[:3])}) ({skills_score}/{skills_max})"
            )
        else:
            skills_score = round(skills_max * 0.28)
            reasons.append(
                f"Low overlap with listed skills ({', '.join(all_job_skills[:3])}) ({skills_score}/{skills_max})"
            )
    else:
        skills_score = round(skills_max * 0.52)
        reasons.append(
            f"General technical domain alignment ({skills_score}/{skills_max})"
        )

    # 4. Location Compatibility (10 pts)
    loc_max = int(w.get("location_compatibility", 10))
    norm_loc = normalize_text(loc)
    pref_locs = [normalize_text(p) for p in prefs.get("preferred_locations", []) if p]
    remote_pref = prefs.get("remote_preference", "include_remote")

    loc_score = 0
    if is_remote or "remote" in norm_loc:
        if remote_pref in ("include_remote", "remote_only") or any(
            "remote" in p for p in pref_locs
        ):
            loc_score = loc_max
            reasons.append(
                f"Remote role compatible with India preferences ({loc_score}/{loc_max})"
            )
        else:
            loc_score = round(loc_max * 0.6)
    elif any(
        alias in norm_loc for alias in ("hyderabad", "telangana", "secunderabad")
    ) and (not pref_locs or any("hyderabad" in p for p in pref_locs)):
        loc_score = loc_max
        reasons.append(f"Preferred location match: Hyderabad ({loc_score}/{loc_max})")
    elif any(
        alias in norm_loc for alias in ("bengaluru", "bangalore", "karnataka")
    ) and (
        not pref_locs or any("bengaluru" in p or "bangalore" in p for p in pref_locs)
    ):
        loc_score = loc_max
        reasons.append(f"Preferred location match: Bengaluru ({loc_score}/{loc_max})")
    elif any(p in norm_loc for p in pref_locs if "remote" not in p):
        loc_score = loc_max
        reasons.append(f"Matches preferred location ({loc_score}/{loc_max})")
    elif any(
        c in norm_loc
        for c in (
            "pune",
            "chennai",
            "mumbai",
            "delhi",
            "noida",
            "gurgaon",
            "gurugram",
            "india",
        )
    ):
        loc_score = round(loc_max * 0.6)
        reasons.append(f"Indian tech hub location: {loc} ({loc_score}/{loc_max})")
    elif norm_loc:
        non_india = (
            "united states",
            "usa",
            "uk",
            "canada",
            "germany",
            "singapore",
            "australia",
            "dubai",
        )
        if any(ni in norm_loc for ni in non_india):
            is_rejected = True
            exclusion_reasons.append(f"Location is outside India: {loc}")
        else:
            loc_score = round(loc_max * 0.5)
    else:
        loc_score = round(loc_max * 0.5)
        missing_warnings.append("Location field missing from listing.")

    # 5. Job Description Relevance (10 pts)
    desc_max = int(w.get("description_relevance", 10))
    if not desc:
        desc_score = round(desc_max * 0.6)
        if (
            "Job skills and description were not provided by source."
            not in missing_warnings
        ):
            missing_warnings.append("Full job description not fetched yet.")
    else:
        d_low = desc.lower()
        hits = sum(1 for term in DOMAIN_RICH_TERMS if term in d_low)
        if hits >= 4:
            desc_score = desc_max
            reasons.append(
                f"Strong engineering description alignment ({desc_score}/{desc_max})"
            )
        elif hits >= 2:
            desc_score = round(desc_max * 0.8)
            reasons.append(
                f"Relevant engineering description ({desc_score}/{desc_max})"
            )
        elif hits == 1:
            desc_score = round(desc_max * 0.6)
        else:
            desc_score = round(desc_max * 0.5)

    # 6. Freshness (5 pts) — uses ONLY original posting date, never discovery date
    fresh_max = int(w.get("freshness", 5))
    freshness_score = round(fresh_max * 0.4)
    if date_posted_raw:
        try:
            p_date = (
                date.fromisoformat(str(date_posted_raw)[:10])
                if not isinstance(date_posted_raw, date)
                else date_posted_raw
            )
            days_old = (date.today() - p_date).days
            if days_old <= 1:
                freshness_score = fresh_max
                reasons.append(
                    f"Posted within 24 hours ({freshness_score}/{fresh_max})"
                )
            elif days_old <= 3:
                freshness_score = round(fresh_max * 0.8)
            elif days_old <= 7:
                freshness_score = round(fresh_max * 0.6)
            elif days_old <= 14:
                freshness_score = round(fresh_max * 0.4)
            else:
                freshness_score = round(fresh_max * 0.2)
        except Exception:
            missing_warnings.append("Posting date could not be parsed.")
    else:
        missing_warnings.append("Original posting date unknown.")

    min_score = int(prefs.get("min_matching_score", 70))
    if is_rejected:
        total_score = 0
    else:
        raw_sum = (
            title_score
            + exp_score
            + skills_score
            + loc_score
            + desc_score
            + freshness_score
        )
        total_score = min(100, round(raw_sum * 100 / total_weight))

    passed = (
        (total_score >= min_score)
        and (not is_rejected)
        and (elig.status != "not_eligible")
    )

    return {
        "total_score": total_score,
        "passed_threshold": passed,
        "role_score": title_score,  # legacy key compatibility
        "title_score": title_score,
        "experience_score": exp_score,
        "skills_score": skills_score,
        "location_score": loc_score,
        "description_score": desc_score,
        "freshness_score": freshness_score,
        "fresher_category": elig.legacy_category,
        "eligibility_status": elig.status,
        "eligibility_explanation": elig.explanation,
        "min_experience_years": elig.min_experience_years,
        "max_experience_years": elig.max_experience_years,
        "matching_skills": matching_skills,
        "missing_required_skills": missing_required,
        "missing_preferred_skills": missing_preferred,
        "is_rejected": is_rejected,
        "rejection_reason": "; ".join(exclusion_reasons) if exclusion_reasons else None,
        "exclusion_reasons": exclusion_reasons,
        "reasons": reasons,
        "missing_info_warnings": list(dict.fromkeys(missing_warnings)),
    }
