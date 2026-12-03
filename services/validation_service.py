from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import pandas as pd

from jobspy.util import parse_relative_date


def clean_scalar(val: Any) -> Any:
    """Convert Pandas NaN/NA/NaT and string 'nan'/'none' into None."""
    if val is None:
        return None
    if isinstance(val, (list, dict, tuple, set)):
        return val
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return None
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(val, str) and val.strip().lower() in ("nan", "nat", "none", "<na>"):
        return None
    return val


def safe_str(val: Any) -> str:
    cleaned = clean_scalar(val)
    return str(cleaned).strip() if cleaned is not None else ""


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

SKILL_ALIASES: dict[str, list[str]] = {
    "Java": ["java", "core java", "java 8", "java 11", "java 17", "java 21"],
    "Spring Boot": ["spring boot", "springboot", "spring framework", "spring mvc"],
    "Python": ["python", "python3"],
    "JavaScript": ["javascript", "js", "es6"],
    "TypeScript": ["typescript", "ts"],
    "React.js": ["react.js", "reactjs", "react"],
    "Node.js": ["node.js", "nodejs", "express.js", "expressjs"],
    "REST APIs": ["rest api", "rest apis", "restful", "restful api", "rest"],
    "MySQL": ["mysql"],
    "PostgreSQL": ["postgresql", "postgres"],
    "MongoDB": ["mongodb", "mongo"],
    "SQL": ["sql", "rdbms"],
    "Git": ["git"],
    "GitHub": ["github"],
    "Generative AI": ["generative ai", "genai", "gen ai"],
    "AI Agents": [
        "ai agent",
        "ai agents",
        "agentic ai",
        "langgraph",
        "autogen",
        "crewai",
    ],
    "LLM": [
        "llm",
        "llms",
        "large language model",
        "large language models",
        "rag",
        "langchain",
    ],
    "Workflow Automation": [
        "workflow automation",
        "n8n",
        "zapier",
        "make.com",
        "rpa",
        "automation workflow",
    ],
    "Docker": ["docker"],
    "Kubernetes": ["kubernetes", "k8s"],
    "AWS": ["aws", "amazon web services"],
    "PyTorch": ["pytorch"],
    "TensorFlow": ["tensorflow"],
    "Scikit-Learn": ["scikit-learn", "sklearn", "scikit learn"],
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "Machine Learning": ["machine learning", "ml"],
    "Deep Learning": ["deep learning", "neural network"],
    "NLP": ["nlp", "natural language processing"],
    "FastAPI": ["fastapi"],
    "Django": ["django"],
    "Flask": ["flask"],
    "HTML/CSS": ["html", "css", "tailwind"],
    "Testing/QA": ["selenium", "junit", "pytest", "postman", "playwright", "cypress"],
}

TITLE_SYNONYMS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bsde\s*[-–]?\s*(?:1|i)\b", re.I), "software development engineer 1"),
    (re.compile(r"\bsde\b", re.I), "software development engineer"),
    (
        re.compile(r"\bsoftware development engineer\s*(?:1|i)\b", re.I),
        "software development engineer 1",
    ),
    (re.compile(r"\bfull[\s-]*stack\b", re.I), "full stack"),
    (re.compile(r"\bfront[\s-]*end\b", re.I), "frontend"),
    (re.compile(r"\bback[\s-]*end\b", re.I), "backend"),
    (re.compile(r"\bbackend java developer\b", re.I), "java backend developer"),
    (re.compile(r"\bentry[\s-]*level\b", re.I), "entry level"),
    (re.compile(r"\b(?:jr\.?|junior)\b", re.I), "junior"),
    (re.compile(r"\b(?:sr\.?|senior)\b", re.I), "senior"),
    (re.compile(r"\bgen[\s-]*ai\b", re.I), "generative ai"),
    (re.compile(r"\bai[\s/]*ml\b", re.I), "ai ml"),
    (re.compile(r"\bget\b", re.I), "graduate engineer trainee"),
]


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
        return urlunparse(
            (
                parsed.scheme.lower(),
                parsed.netloc.lower(),
                parsed.path.rstrip("/"),
                "",
                clean_query,
                "",
            )
        )
    except Exception:
        return url.strip().rstrip("/")


def normalize_text(text: str | None) -> str:
    """Normalize text for consistent comparison (lowercase, strip punctuation)."""
    if not text or not isinstance(text, str):
        return ""
    cleaned = re.sub(r"[^\w\s]", " ", text.lower())
    return " ".join(cleaned.split())


def canonicalize_title(title: str | None) -> str:
    """Normalize job title including role synonyms for matching and deduplication."""
    if not title:
        return ""
    text = title.strip().lower()
    for pattern, repl in TITLE_SYNONYMS:
        text = pattern.sub(repl, text)
    # Normalize token order for "backend java developer" vs "java backend developer"
    norm = normalize_text(text)
    if norm == "backend java developer":
        norm = "java backend developer"
    return norm


def extract_source_job_id(raw_id: str | None, site: str, job_url: str) -> str:
    if raw_id:
        s = str(raw_id).strip()
        for prefix in ("li-", "nk-", "in-"):
            if s.startswith(prefix):
                return s[len(prefix) :]
        return s
    if site == "linkedin":
        m = re.search(r"/jobs/view/(\d+)", job_url)
        if m:
            return m.group(1)
    if site == "indeed":
        m = re.search(r"[?&]jk=([A-Za-z0-9_-]+)", job_url)
        if m:
            return m.group(1)
    if site == "naukri":
        m = re.search(r"-(\d{6,})(?:\?|$)", job_url)
        if m:
            return m.group(1)
    return ""


def extract_requisition_id(
    description: str | None, job_url: str | None = None
) -> str | None:
    text = f"{description or ''} {job_url or ''}"
    m = re.search(
        r"(?:requisition\s*(?:id|number|#)|req(?:uest)?\s*(?:id|#)|job\s*req(?:uisition)?\s*id)\s*[:#-]?\s*([A-Z0-9-]{4,20})",
        text,
        re.I,
    )
    if m:
        return m.group(1).upper()
    return None


def extract_skills_from_text(
    title: str | None,
    description: str | None,
    explicit_skills: Any = None,
) -> tuple[list[str], list[str]]:
    """
    Extract (required_skills, preferred_skills) from explicit skill tags + description.
    Never invents skills absent from source text.
    """
    found_required: list[str] = []
    found_preferred: list[str] = []

    raw_explicit = ""
    if isinstance(explicit_skills, list):
        raw_explicit = ", ".join(str(x) for x in explicit_skills if x)
    elif explicit_skills:
        raw_explicit = str(explicit_skills)

    base_text = f" {title or ''} {raw_explicit} ".lower()
    desc_text = (description or "").lower()

    # Split preferred section if identifiable
    pref_match = re.search(
        r"(?:preferred|nice to have|good to have|bonus|plus)\s*(?:skills|qualifications)?\s*:?([\s\S]{0,600})",
        desc_text,
        re.I,
    )
    pref_section = pref_match.group(1).lower() if pref_match else ""

    for canonical, aliases in SKILL_ALIASES.items():
        matched = False
        for alias in aliases:
            pattern = rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])"
            if re.search(pattern, base_text) or re.search(pattern, desc_text):
                matched = True
                if (
                    pref_section
                    and re.search(pattern, pref_section)
                    and not re.search(
                        pattern, desc_text[: pref_match.start()] if pref_match else ""
                    )
                ):
                    if canonical not in found_preferred:
                        found_preferred.append(canonical)
                else:
                    if canonical not in found_required:
                        found_required.append(canonical)
                break
        if not matched and raw_explicit:
            # Keep clean explicit comma-separated skills if they match canonical
            pass

    return found_required, found_preferred


def normalize_work_mode(
    is_remote: Any,
    work_from_home_type: Any,
    title: Any,
    location: Any,
    description: Any = None,
) -> str:
    wfh_str = safe_str(work_from_home_type)
    title_str = safe_str(title)
    loc_str = safe_str(location)
    desc_str = safe_str(description)
    remote_bool = bool(clean_scalar(is_remote))

    combined = f"{wfh_str} {title_str} {loc_str}".lower()
    if "hybrid" in combined:
        return "hybrid"
    if remote_bool or any(
        tok in combined for tok in ("remote", "work from home", "wfh")
    ):
        return "remote"
    if wfh_str and "office" in wfh_str.lower():
        return "onsite"
    if desc_str:
        d_low = desc_str[:1000].lower()
        if "hybrid" in d_low:
            return "hybrid"
        if "work from office" in d_low or "on-site" in d_low or "onsite" in d_low:
            return "onsite"
    return "unknown"


def normalize_employment_type(job_type: Any, title: Any) -> str:
    cleaned_jt = clean_scalar(job_type)
    if isinstance(cleaned_jt, list):
        raw = ", ".join(str(x.value if hasattr(x, "value") else x) for x in cleaned_jt)
    else:
        raw = safe_str(cleaned_jt)
    low = f"{raw} {safe_str(title)}".lower()
    if "intern" in low:
        return "internship"
    if "contract" in low or "temporary" in low:
        return "contract"
    if "part" in low:
        return "parttime"
    if "full" in low or "permanent" in low:
        return "fulltime"
    return raw.strip().lower() or "unknown"


def normalize_posted_date(raw_date: Any) -> str | None:
    cleaned = clean_scalar(raw_date)
    if cleaned is None:
        return None
    s = str(cleaned).strip()
    if not s or s.lower() in ("none", "nan", "nat", "unknown"):
        return None
    parsed = parse_relative_date(s)
    return parsed.isoformat() if parsed else None


def normalize_job_record(raw_rec: Mapping[Any, Any]) -> dict[str, Any]:
    """Validate and normalize a single raw job record into standardized schema fields."""
    rec = {str(k): clean_scalar(v) for k, v in raw_rec.items()}
    site = safe_str(rec.get("site")).lower()
    title = safe_str(rec.get("title"))
    job_url = safe_str(rec.get("job_url"))
    clean_url = normalize_url(job_url)
    source_job_id = extract_source_job_id(
        safe_str(rec.get("id")) or None, site, job_url
    )
    company = safe_str(rec.get("company")) or None
    location = safe_str(rec.get("location")) or None
    description = safe_str(rec.get("description")) or None
    exp_range = safe_str(rec.get("experience_range")) or None

    req_skills, pref_skills = extract_skills_from_text(
        title, description, rec.get("skills")
    )
    work_mode = normalize_work_mode(
        rec.get("is_remote"),
        rec.get("work_from_home_type"),
        title,
        location,
        description,
    )
    employment_type = normalize_employment_type(rec.get("job_type"), title)
    date_posted = normalize_posted_date(rec.get("date_posted"))
    requisition_id = extract_requisition_id(description, job_url)

    is_valid = bool(title and job_url and site)
    raw_evidence = {
        "raw_title": title,
        "raw_location": location,
        "raw_experience_range": exp_range,
        "raw_date_posted": str(rec.get("date_posted"))
        if rec.get("date_posted") is not None
        else None,
        "raw_job_level": rec.get("job_level"),
    }

    return {
        **rec,
        "site": site,
        "source_job_id": source_job_id,
        "job_url": job_url,
        "clean_url": clean_url,
        "title": title,
        "norm_title": canonicalize_title(title),
        "company": company,
        "norm_company": normalize_text(company),
        "location": location,
        "description": description,
        "experience_range": exp_range,
        "date_posted": date_posted,
        "work_mode": work_mode,
        "employment_type": employment_type,
        "required_skills": req_skills,
        "preferred_skills": pref_skills,
        "requisition_id": requisition_id,
        "raw_evidence": json.dumps(raw_evidence, default=str),
        "is_valid": is_valid,
    }
