from __future__ import annotations

import json
import logging
import re
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import pandas as pd

logger = logging.getLogger("jobspy.storage")

TRACKING_PARAMS = {
    "refid",
    "trackingid",
    "trk",
    "midtoken",
    "ek",
    "eid",
    "utmsource",
    "utmmedium",
    "utmcampaign",
    "utmterm",
    "utmcontent",
    "from",
    "vjs",
    "tk",
    "advn",
    "sjdu",
    "cmp",
    "f",
}


def normalize_url(url: str | None) -> str:
    """Strip tracking queries, hashes, and canonicalize job URLs."""
    if not url or not isinstance(url, str):
        return ""
    try:
        parsed = urlparse(url.strip())
        query_pairs = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower().replace("_", "").replace("-", "") not in TRACKING_PARAMS
        ]
        clean_query = urlencode(query_pairs)
        clean_url = urlunparse(
            (
                parsed.scheme.lower(),
                parsed.netloc.lower(),
                parsed.path.rstrip("/"),
                "",
                clean_query,
                "",
            )
        )
        return clean_url
    except Exception:
        return url.strip().rstrip("/")


def normalize_text(text: str | None) -> str:
    """Normalize text for consistent comparison (lowercase, strip punctuation)."""
    if not text or not isinstance(text, str):
        return ""
    cleaned = re.sub(r"[^\w\s]", " ", text.lower())
    return " ".join(cleaned.split())


def generate_vacancy_key(
    company: str | None, title: str | None, location: str | None
) -> str:
    """Generate cross-board vacancy key for same role at same company & city."""
    norm_comp = normalize_text(company)
    norm_title = normalize_text(title)
    norm_loc = normalize_text(location)
    loc_parts = norm_loc.split()
    primary_city = loc_parts[0] if loc_parts else ""
    return f"{norm_comp}|{norm_title}|{primary_city}"


# ==============================================================================
# TARGET DOMAINS & EXCLUSION RULES
# ==============================================================================

EXCLUDED_ROLE_TERMS = [
    # Sales & Marketing & Business Development
    "sales",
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
    # Customer Support & IT Helpdesk & Operations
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
    # Non-technical operations & HR
    "operations executive",
    "operations associate",
    "back office",
    "admin executive",
    "hr executive",
    "recruiter",
    "talent acquisition",
    "human resources",
    "payroll",
    # Manual data entry
    "data entry",
    "data entry operator",
    "computer operator",
    "typing",
    "typist",
    # Finance / Non-tech Banking Compliance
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
    # Non-technical analysts
    "procurement analyst",
    "supply chain analyst",
    "equity research",
    "claims analyst",
    # Hardware & Network without software dev
    "hardware engineer",
    "hardware technician",
    "cctv technician",
    "network technician",
]

# Core target roles in Software Development
SOFTWARE_TARGET_ROLES = [
    "software engineer",
    "associate software engineer",
    "software developer",
    "associate software developer",
    "junior software engineer",
    "graduate software engineer",
    "entry level software engineer",
    "entry-level software engineer",
    "full stack developer",
    "full-stack developer",
    "python full stack developer",
    "java full stack developer",
    "front end developer",
    "frontend developer",
    "back end developer",
    "backend developer",
    "java developer",
    "python developer",
    "backend engineer",
    "frontend engineer",
    "web developer",
    "application developer",
    "software development engineer",
    "sde",
    "sde 1",
    "sde i",
    "sde-1",
    "sde-i",
    "application engineer",
    "software engineer intern",
    "software developer intern",
    "full stack developer intern",
    "front end developer intern",
    "frontend developer intern",
    "back end developer intern",
    "backend developer intern",
    "java developer intern",
    "python developer intern",
    "react developer",
    "spring boot developer",
    "node developer",
    "angular developer",
]

# Core target roles in Data Science and Data Engineering
DATA_TARGET_ROLES = [
    "data scientist",
    "associate data scientist",
    "junior data scientist",
    "data analyst",
    "associate data analyst",
    "junior data analyst",
    "business data analyst",
    "data engineer",
    "associate data engineer",
    "junior data engineer",
    "big data engineer",
    "analytics engineer",
    "machine learning engineer",
    "ai ml engineer",
    "ai/ml engineer",
    "junior machine learning engineer",
    "data science intern",
    "data analyst intern",
    "data engineer intern",
    "machine learning intern",
]

# Core target roles in Artificial Intelligence
AI_TARGET_ROLES = [
    "ai engineer",
    "associate ai engineer",
    "junior ai engineer",
    "generative ai engineer",
    "genai engineer",
    "ai application developer",
    "ai software engineer",
    "applied ai engineer",
    "llm engineer",
    "ai agent engineer",
    "nlp engineer",
    "deep learning engineer",
    "mlops engineer",
    "applied machine learning engineer",
    "aml engineer",
    "associate aml engineer",
    "junior aml engineer",
]

# Technical skills vocabulary for skill alignment scoring
TECH_SKILLS = [
    # Languages
    "python",
    "java",
    "c++",
    "c#",
    "golang",
    "rust",
    "javascript",
    "typescript",
    "sql",
    # Frameworks & Backend/Frontend
    "react",
    "angular",
    "vue",
    "node",
    "nodejs",
    "django",
    "fastapi",
    "flask",
    "spring",
    "spring boot",
    "springboot",
    "rest api",
    "microservices",
    "html",
    "css",
    # Data & AI
    "pandas",
    "numpy",
    "pytorch",
    "tensorflow",
    "keras",
    "scikit-learn",
    "scikit",
    "machine learning",
    "deep learning",
    "nlp",
    "llm",
    "generative ai",
    "computer vision",
    "spark",
    "pyspark",
    "hadoop",
    "kafka",
    "power bi",
    "tableau",
    "etl",
    "airflow",
    # Cloud & Tools
    "docker",
    "kubernetes",
    "aws",
    "azure",
    "gcp",
    "git",
    "data structures",
    "algorithms",
]

CONFIRMED_FRESHER_KEYWORDS = [
    "fresher",
    "freshers",
    "entry level",
    "entrylevel",
    "graduate engineer trainee",
    "get",
    "software engineer intern",
    "software developer intern",
    "developer intern",
    "internship",
    "intern",
    "trainee software engineer",
    "trainee",
    "campus",
    "0 1 years",
    "0 2 years",
    "0 to 1 years",
    "0 to 2 years",
    "batch 2024",
    "batch 2025",
    "batch 2026",
    "apprentice",
    "apprenticeship",
]

LIKELY_FRESHER_KEYWORDS = [
    "associate software engineer",
    "associate engineer",
    "associate developer",
    "junior developer",
    "junior software engineer",
    "junior engineer",
    "associate",
    "junior",
    "jr",
    "jr.",
    "sde 1",
    "sde i",
    "sde-1",
    "sde1",
    "sde-i",
    "software engineer 1",
    "engineer 1",
    "engineer i",
    "software engineer i",
    "level 1",
    "l1",
]

SENIOR_KEYWORDS = [
    "senior",
    "sr",
    "lead",
    "principal",
    "architect",
    "director",
    "vp",
    "vice president",
    "head of",
    "manager",
    "staff engineer",
    "5+ years",
    "6+ years",
    "7+ years",
    "8+ years",
    "10+ years",
]


def disambiguate_aml_role(title: str, description: str | None) -> tuple[bool, str]:
    """
    Determine whether 'AML' in title means Anti-Money Laundering (exclude)
    or Applied Machine Learning (include).
    Returns (is_allowed, explanation).
    """
    t_tokens = normalize_text(title).split()
    if "aml" not in t_tokens:
        return True, "not_aml"

    desc = normalize_text(description or "")

    # Check for Anti-Money Laundering indicators in description
    aml_finance_indicators = [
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
    ]
    for ind in aml_finance_indicators:
        if ind in desc:
            return (
                False,
                f"AML role identified as Anti-Money Laundering financial compliance ({ind})",
            )

    # Check for Applied Machine Learning indicators in description
    aml_tech_indicators = [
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
    ]
    for ind in aml_tech_indicators:
        if ind in desc:
            return (
                True,
                f"AML role identified as Applied Machine Learning engineering ({ind})",
            )

    # If title says AML Engineer but has no ML indicators in description, default to unsafe/exclude
    return (
        False,
        "AML role lacks confirmed Applied Machine Learning engineering responsibilities",
    )


def classify_fresher_eligibility(
    title: str | None,
    description: str | None = None,
    experience_range: str | None = None,
    job_type: str | None = None,
) -> str:
    """Classify fresher eligibility: confirmed, likely, experienced, or unknown."""
    t_norm = f" {normalize_text(title)} "
    d_norm = f" {normalize_text(description[:1500])} " if description else ""
    e_raw = str(experience_range or "").strip().lower()

    # Senior signals in title
    for s_kw in SENIOR_KEYWORDS:
        if f" {s_kw} " in t_norm:
            return "experienced"

    # Experience range check
    if e_raw:
        if re.search(r"\b0\s*[-–to\s]+\s*[12]\b", e_raw):
            return "confirmed"
        if re.search(r"\b([3-9]|\d{2,})\s*[-–to\s+]+", e_raw) or re.search(
            r"\b([3-9]|\d{2,})\s*yr", e_raw
        ):
            return "experienced"

    # Confirmed fresher in title or job_type
    if job_type and "internship" in str(job_type).lower():
        return "confirmed"

    for f_kw in CONFIRMED_FRESHER_KEYWORDS:
        if f" {f_kw} " in t_norm:
            return "confirmed"

    # Confirmed fresher in description
    for f_kw in (
        "fresher",
        "freshers",
        "entry level",
        "graduate engineer trainee",
        "no experience required",
    ):
        if f" {f_kw} " in d_norm:
            return "confirmed"

    # Likely fresher (associate / junior roles)
    for l_kw in LIKELY_FRESHER_KEYWORDS:
        if f" {l_kw} " in t_norm:
            return "likely"

    return "unknown"


def calculate_relevance_score(job: dict[str, Any]) -> dict[str, Any]:
    """
    Assign a comprehensive 0-100 relevance score:
      - Role alignment:               up to 40 pts
      - Experience compatibility:     up to 25 pts
      - Technical skills alignment:   up to 20 pts
      - Location compatibility:       up to 10 pts
      - Freshness of listing:         up to 5 pts
    Requires score >= 70 and not explicitly rejected to pass threshold.
    """
    title = str(job.get("title") or "")
    desc = str(job.get("description") or "")
    exp_range = str(job.get("experience_range") or "")
    loc = str(job.get("location") or "")
    date_posted_raw = job.get("date_posted")
    is_remote = bool(job.get("is_remote"))

    norm_title = normalize_text(title)
    t_spaced = f" {norm_title} "
    reasons: list[str] = []
    is_rejected = False
    rejection_reason: str | None = None

    # -------------------------------------------------------------------------
    # 1. Role Alignment (0 - 40 pts)
    # -------------------------------------------------------------------------
    role_score = 0

    # A. Check for excluded non-technical roles
    for excl in EXCLUDED_ROLE_TERMS:
        if f" {excl} " in t_spaced:
            is_rejected = True
            rejection_reason = f"Excluded non-technical role: '{excl}'"
            break

    # B. Special AML Disambiguation Check
    if not is_rejected and "aml" in norm_title.split():
        aml_allowed, aml_msg = disambiguate_aml_role(title, desc)
        if not aml_allowed:
            is_rejected = True
            rejection_reason = aml_msg

    # C. Match approved technical domains
    if not is_rejected:
        all_approved = SOFTWARE_TARGET_ROLES + DATA_TARGET_ROLES + AI_TARGET_ROLES
        is_exact_match = any(target in norm_title for target in all_approved)

        if is_exact_match:
            role_score = 40
            reasons.append("Exact target software/data/AI title match (40/40)")
        else:
            # Check for strong technical software / data / AI keywords
            tech_role_words = [
                "developer",
                "engineer",
                "scientist",
                "programmer",
                "coder",
                "sde",
            ]
            tech_domains = [
                "software",
                "data",
                "ai",
                "ml",
                "web",
                "backend",
                "frontend",
                "full stack",
                "fullstack",
                "cloud",
                "devops",
            ]
            has_tech_word = any(w in norm_title for w in tech_role_words)
            has_domain = any(d in norm_title for d in tech_domains)

            if has_tech_word and has_domain:
                role_score = 35
                reasons.append(
                    "Closely related technical software/data/AI role (35/40)"
                )
            elif has_tech_word:
                role_score = 25
                reasons.append("General engineering title (25/40)")
            else:
                is_rejected = True
                rejection_reason = f"Title '{title}' does not indicate software, data, or AI engineering"

    # -------------------------------------------------------------------------
    # 2. Experience-Level Compatibility (0 - 25 pts)
    # -------------------------------------------------------------------------
    experience_score = 0
    fresher_cat = classify_fresher_eligibility(
        title, desc, exp_range, job.get("job_type")
    )

    # Penalty for Senior / Lead roles
    is_senior = any(f" {s} " in t_spaced for s in SENIOR_KEYWORDS)
    if is_senior:
        experience_score = 0
        reasons.append("Senior/Lead role unsuitable for entry-level (0/25)")
    elif fresher_cat == "confirmed":
        experience_score = 25
        reasons.append("Confirmed fresher / 0-1 yr entry-level position (25/25)")
    elif fresher_cat == "likely":
        experience_score = 20
        reasons.append("Associate / Junior entry-level position (20/25)")
    elif fresher_cat == "unknown":
        # Check if experience range says 1-2 years or reasonable entry-level
        e_norm = normalize_text(exp_range)
        if re.search(r"\b[12]\s*[-–to\s]+\s*[23]\b", e_norm):
            experience_score = 15
            reasons.append("Reasonable 1-2 years experience requirement (15/25)")
        else:
            experience_score = 15
            reasons.append("Moderate experience criteria / unspecified (15/25)")
    else:  # experienced
        experience_score = 5
        reasons.append("Requires multiple years of experience (5/25)")

    # -------------------------------------------------------------------------
    # 3. Technical Skills Alignment (0 - 20 pts)
    # -------------------------------------------------------------------------
    skills_score = 0
    full_text = (
        f"{norm_title} {desc[:2000].lower()} {str(job.get('skills') or '').lower()}"
    )
    matched_skills = [skill for skill in TECH_SKILLS if skill in full_text]

    if len(matched_skills) >= 3:
        skills_score = 20
        reasons.append(
            f"Strong technical skills alignment ({', '.join(matched_skills[:3])}) (20/20)"
        )
    elif len(matched_skills) == 2:
        skills_score = 15
        reasons.append(
            f"Good technical skills alignment ({', '.join(matched_skills[:2])}) (15/20)"
        )
    elif len(matched_skills) == 1 or any(
        s in norm_title for s in ["java", "python", "react", "sql"]
    ):
        skills_score = 10
        reasons.append(
            f"Basic technical skills alignment ({matched_skills[0] if matched_skills else 'title language'}) (10/20)"
        )
    else:
        skills_score = 5
        reasons.append("General software development skills (5/20)")

    # -------------------------------------------------------------------------
    # 4. Location Compatibility (0 - 10 pts)
    # Priority: 1. Hyderabad | 2. Remote (India) | 3. Bengaluru | 4. Other India
    # -------------------------------------------------------------------------
    location_score = 0
    norm_loc = normalize_text(loc)

    if "hyderabad" in norm_loc or "telangana" in norm_loc:
        location_score = 10
        reasons.append("Priority 1 location: Hyderabad (10/10)")
    elif is_remote or "remote" in norm_loc:
        location_score = 9
        reasons.append("Priority 2 location: Remote (India-eligible) (9/10)")
    elif "bengaluru" in norm_loc or "bangalore" in norm_loc or "karnataka" in norm_loc:
        location_score = 8
        reasons.append("Priority 3 location: Bengaluru (8/10)")
    elif any(
        c in norm_loc
        for c in [
            "pune",
            "chennai",
            "mumbai",
            "delhi",
            "noida",
            "gurgaon",
            "gurugram",
            "india",
        ]
    ):
        location_score = 6
        reasons.append(f"Priority 4 Indian location: {loc} (6/10)")
    elif norm_loc:
        # Check if outside India
        non_india_indicators = [
            "united states",
            "usa",
            "uk",
            "canada",
            "germany",
            "singapore",
            "australia",
        ]
        if any(ni in norm_loc for ni in non_india_indicators):
            location_score = 0
            is_rejected = True
            rejection_reason = f"Location is outside India: {loc}"
        else:
            location_score = 5
    else:
        location_score = 5

    # -------------------------------------------------------------------------
    # 5. Freshness of the Listing (0 - 5 pts)
    # -------------------------------------------------------------------------
    freshness_score = 1
    if date_posted_raw:
        try:
            if isinstance(date_posted_raw, str):
                p_date = date.fromisoformat(date_posted_raw[:10])
            elif isinstance(date_posted_raw, date):
                p_date = date_posted_raw
            else:
                p_date = None

            if p_date:
                days_old = (date.today() - p_date).days
                if days_old <= 1:
                    freshness_score = 5
                    reasons.append("Posted within past 24 hours (5/5)")
                elif days_old <= 3:
                    freshness_score = 4
                    reasons.append("Posted within past 3 days (4/5)")
                elif days_old <= 7:
                    freshness_score = 3
                    reasons.append("Posted within past week (3/5)")
                elif days_old <= 14:
                    freshness_score = 2
                    reasons.append("Posted within past 2 weeks (2/5)")
                else:
                    freshness_score = 1
                    reasons.append(f"Posted {days_old} days ago (1/5)")
        except Exception:
            freshness_score = 2
    else:
        freshness_score = 2

    # -------------------------------------------------------------------------
    # Total Score Calculation
    # -------------------------------------------------------------------------
    if is_rejected:
        total_score = 0
    else:
        total_score = min(
            100,
            role_score
            + experience_score
            + skills_score
            + location_score
            + freshness_score,
        )

    passed = (total_score >= 70) and not is_rejected

    return {
        "total_score": total_score,
        "passed_threshold": passed,
        "role_score": role_score,
        "experience_score": experience_score,
        "skills_score": skills_score,
        "location_score": location_score,
        "freshness_score": freshness_score,
        "fresher_category": fresher_cat,
        "is_rejected": is_rejected,
        "rejection_reason": rejection_reason,
        "reasons": reasons,
    }


class JobDatabase:
    """SQLite persistence layer for storing, updating, and deduplicating job records."""

    def __init__(self, db_path: str | Path = "jobs.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=20.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    site TEXT NOT NULL,
                    job_url TEXT NOT NULL,
                    job_url_direct TEXT,
                    clean_url TEXT,
                    title TEXT NOT NULL,
                    norm_title TEXT,
                    company TEXT,
                    norm_company TEXT,
                    location TEXT,
                    date_posted TEXT,
                    job_type TEXT,
                    salary_source TEXT,
                    interval TEXT,
                    min_amount REAL,
                    max_amount REAL,
                    currency TEXT,
                    is_remote INTEGER,
                    job_level TEXT,
                    job_function TEXT,
                    listing_type TEXT,
                    emails TEXT,
                    description TEXT,
                    company_industry TEXT,
                    company_url TEXT,
                    company_logo TEXT,
                    skills TEXT,
                    experience_range TEXT,
                    company_rating REAL,
                    company_reviews_count INTEGER,
                    vacancy_key TEXT,
                    alternate_sources TEXT,
                    fresher_category TEXT,
                    relevance_score INTEGER DEFAULT 0,
                    score_breakdown TEXT,
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_clean_url ON jobs(clean_url);
                CREATE INDEX IF NOT EXISTS idx_vacancy_key ON jobs(vacancy_key);
                CREATE INDEX IF NOT EXISTS idx_site ON jobs(site);
                CREATE INDEX IF NOT EXISTS idx_date_posted ON jobs(date_posted);
            """)

            # Ensure new columns exist for existing databases
            cursor = conn.cursor()
            cursor.execute("PRAGMA table_info(jobs)")
            cols = {row["name"] for row in cursor.fetchall()}
            if "relevance_score" not in cols:
                cursor.execute(
                    "ALTER TABLE jobs ADD COLUMN relevance_score INTEGER DEFAULT 0"
                )
            if "score_breakdown" not in cols:
                cursor.execute("ALTER TABLE jobs ADD COLUMN score_breakdown TEXT")
            conn.commit()

            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_relevance_score ON jobs(relevance_score)"
            )
            conn.commit()

    def upsert_jobs(
        self,
        jobs_df: pd.DataFrame,
        min_score: int = 70,
        fresher_only: bool = False,
        entry_level_only: bool = False,
    ) -> dict[str, Any]:
        """
        Upsert a batch of jobs into SQLite:
        - Evaluates strict relevance and 0-100 relevance score
        - Filters out jobs with score < min_score
        - Optionally filters strictly for fresher/intern eligible roles
        - Optionally filters out senior/experienced roles (keeping entry-level 0-2 yrs)
        - Returns stats: total_processed, new_jobs, duplicates_merged, updated_jobs, filtered_low_score
        """
        if jobs_df.empty:
            return {
                "total_processed": 0,
                "new_jobs": 0,
                "duplicates_merged": 0,
                "updated_jobs": 0,
                "filtered_low_score": 0,
            }

        now_iso = datetime.now(timezone.utc).isoformat()
        records = jobs_df.to_dict("records")

        new_count = 0
        updated_count = 0
        merged_count = 0
        filtered_count = 0

        with self._get_connection() as conn:
            cursor = conn.cursor()

            for rec in records:
                score_data = calculate_relevance_score(rec)
                score = score_data["total_score"]

                # Strictly filter out jobs below required relevance threshold (70)
                if score < min_score or score_data["is_rejected"]:
                    filtered_count += 1
                    continue

                # Filter for fresher/intern only if requested
                if fresher_only and score_data["fresher_category"] not in (
                    "confirmed",
                    "likely",
                ):
                    filtered_count += 1
                    continue

                # Filter out senior/experienced roles if entry-level is requested
                if entry_level_only and score_data["fresher_category"] == "experienced":
                    filtered_count += 1
                    continue

                job_id = str(rec.get("id") or "")
                site = str(rec.get("site") or "")
                raw_url = str(rec.get("job_url") or "")
                clean_url = normalize_url(raw_url)
                title = str(rec.get("title") or "")
                company = str(rec.get("company") or "")
                loc = str(rec.get("location") or "")
                norm_title = normalize_text(title)
                norm_comp = normalize_text(company)
                vac_key = generate_vacancy_key(company, title, loc)

                cursor.execute(
                    "SELECT id, site, alternate_sources FROM jobs WHERE id = ? OR (clean_url = ? AND clean_url != '')",
                    (job_id, clean_url),
                )
                existing = cursor.fetchone()

                # Cross-portal vacancy linking
                if not existing and vac_key:
                    cursor.execute(
                        "SELECT id, site, alternate_sources FROM jobs WHERE vacancy_key = ? AND vacancy_key != '||'",
                        (vac_key,),
                    )
                    existing_vacancy = cursor.fetchone()
                    if existing_vacancy:
                        existing_id = existing_vacancy["id"]
                        alt_sources = existing_vacancy["alternate_sources"]
                        sources_list = json.loads(alt_sources) if alt_sources else []
                        sources_list.append(
                            {
                                "site": site,
                                "job_id": job_id,
                                "job_url": raw_url,
                                "discovered_at": now_iso,
                            }
                        )
                        cursor.execute(
                            """
                            UPDATE jobs SET
                                last_seen_at = ?,
                                alternate_sources = ?,
                                relevance_score = MAX(relevance_score, ?)
                            WHERE id = ?
                            """,
                            (now_iso, json.dumps(sources_list), score, existing_id),
                        )
                        merged_count += 1
                        continue

                breakdown_json = json.dumps(score_data)

                if existing:
                    cursor.execute(
                        """
                        UPDATE jobs SET
                            last_seen_at = ?,
                            job_url_direct = COALESCE(?, job_url_direct),
                            description = COALESCE(?, description),
                            skills = COALESCE(?, skills),
                            relevance_score = ?,
                            score_breakdown = ?
                        WHERE id = ?
                        """,
                        (
                            now_iso,
                            rec.get("job_url_direct"),
                            rec.get("description"),
                            str(rec.get("skills")) if rec.get("skills") else None,
                            score,
                            breakdown_json,
                            existing["id"],
                        ),
                    )
                    updated_count += 1
                else:
                    cursor.execute(
                        """
                        INSERT INTO jobs (
                            id, site, job_url, job_url_direct, clean_url,
                            title, norm_title, company, norm_company, location,
                            date_posted, job_type, salary_source, interval, min_amount, max_amount,
                            currency, is_remote, job_level, job_function, listing_type,
                            emails, description, company_industry, company_url, company_logo,
                            skills, experience_range, company_rating, company_reviews_count,
                            vacancy_key, alternate_sources, fresher_category, relevance_score,
                            score_breakdown, first_seen_at, last_seen_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            job_id or f"{site}-{hash(clean_url or title)}",
                            site,
                            raw_url,
                            rec.get("job_url_direct"),
                            clean_url,
                            title,
                            norm_title,
                            company,
                            norm_comp,
                            loc,
                            str(rec.get("date_posted"))
                            if rec.get("date_posted")
                            else None,
                            str(rec.get("job_type")) if rec.get("job_type") else None,
                            rec.get("salary_source"),
                            str(rec.get("interval")) if rec.get("interval") else None,
                            rec.get("min_amount"),
                            rec.get("max_amount"),
                            rec.get("currency"),
                            1 if rec.get("is_remote") else 0,
                            rec.get("job_level"),
                            rec.get("job_function"),
                            rec.get("listing_type"),
                            str(rec.get("emails")) if rec.get("emails") else None,
                            rec.get("description"),
                            rec.get("company_industry"),
                            rec.get("company_url"),
                            rec.get("company_logo"),
                            str(rec.get("skills")) if rec.get("skills") else None,
                            rec.get("experience_range"),
                            rec.get("company_rating"),
                            rec.get("company_reviews_count"),
                            vac_key,
                            json.dumps([]),
                            score_data["fresher_category"],
                            score,
                            breakdown_json,
                            now_iso,
                            now_iso,
                        ),
                    )
                    new_count += 1

            conn.commit()

        return {
            "total_processed": len(records),
            "new_jobs": new_count,
            "duplicates_merged": merged_count,
            "updated_jobs": updated_count,
            "filtered_low_score": filtered_count,
        }

    def fetch_all(self, min_score: int = 70, site: str | None = None) -> pd.DataFrame:
        """Query stored jobs matching minimum relevance score (default >= 70)."""
        query = "SELECT * FROM jobs WHERE relevance_score >= ?"
        params: list[Any] = [min_score]
        if site:
            query += " AND site = ?"
            params.append(site)
        query += " ORDER BY relevance_score DESC, date_posted DESC, last_seen_at DESC"

        with self._get_connection() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def count(self, min_score: int = 70) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM jobs WHERE relevance_score >= ?", (min_score,)
            )
            row = cursor.fetchone()
            return int(row[0]) if row else 0
