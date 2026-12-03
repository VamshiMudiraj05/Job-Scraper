from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"

DEFAULT_WEIGHTS: dict[str, int] = {
    "title_relevance": 25,
    "experience_compatibility": 25,
    "technical_skills": 25,
    "location_compatibility": 10,
    "description_relevance": 10,
    "freshness": 5,
}


@dataclass(frozen=True)
class CategoryDefinition:
    key: str
    label: str
    track: str
    roles: list[str]


def load_raw_config(config_path: str | Path | None = None) -> dict[str, Any]:
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def get_categories(
    config_path: str | Path | None = None,
    custom_categories: dict[str, Any] | None = None,
) -> dict[str, CategoryDefinition]:
    raw = load_raw_config(config_path)
    raw_cats = raw.get("search", {}).get("categories", {})
    source = custom_categories if custom_categories else raw_cats

    categories: dict[str, CategoryDefinition] = {}
    for key, val in source.items():
        if isinstance(val, list):
            track = (
                "data"
                if any(
                    tok in key.lower()
                    for tok in ("data", "ai", "artificial", "machine", "analytics")
                )
                else "development"
            )
            label = key.replace("_", " ").title()
            roles = list(dict.fromkeys(str(r).strip() for r in val if str(r).strip()))
        elif isinstance(val, dict):
            label = str(val.get("label") or key.replace("_", " ").title())
            track = str(val.get("track") or "development")
            raw_roles = val.get("roles") or []
            roles = list(
                dict.fromkeys(str(r).strip() for r in raw_roles if str(r).strip())
            )
        else:
            continue
        categories[key] = CategoryDefinition(
            key=key,
            label=label,
            track=track,
            roles=roles,
        )
    return categories


def get_roles_by_track(
    track: str,
    config_path: str | Path | None = None,
    custom_categories: dict[str, Any] | None = None,
) -> list[str]:
    categories = get_categories(config_path, custom_categories)
    roles: list[str] = []
    for cat in categories.values():
        if track == "all" or cat.track == track:
            roles.extend(cat.roles)
    return list(dict.fromkeys(roles))


def deduplicate_terms(terms: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for term in terms:
        cleaned = " ".join(str(term).strip().split())
        norm = cleaned.lower()
        if cleaned and norm not in seen:
            seen.add(norm)
            unique.append(cleaned)
    return unique


def get_default_profile(config_path: str | Path | None = None) -> dict[str, Any]:
    raw = load_raw_config(config_path)
    profile = dict(raw.get("default_profile", {}))
    profile.setdefault("name", "")
    profile.setdefault("email", "")
    profile.setdefault("experience_years", 0.5)
    profile.setdefault("experience_label", "Fresher / 0-1 year")
    profile.setdefault("graduation_year", None)
    profile.setdefault(
        "skills",
        [
            "Java",
            "Spring Boot",
            "Python",
            "JavaScript",
            "React.js",
            "REST APIs",
            "MySQL",
            "MongoDB",
            "Git",
            "GitHub",
            "Generative AI",
            "AI Agents",
            "Workflow Automation",
        ],
    )
    return profile


def get_default_preferences(config_path: str | Path | None = None) -> dict[str, Any]:
    raw = load_raw_config(config_path)
    prefs = dict(raw.get("default_preferences", {}))
    categories = get_categories(config_path)
    prefs.setdefault("preferred_categories", list(categories.keys()))
    prefs.setdefault(
        "target_roles",
        [
            "Java Developer",
            "Software Engineer",
            "Associate Software Engineer",
            "Full Stack Developer",
            "Backend Developer",
            "Python Developer",
            "AI Engineer",
            "Generative AI Engineer",
            "Data Analyst",
            "Graduate Engineer Trainee",
        ],
    )
    prefs.setdefault(
        "preferred_locations", ["Hyderabad", "Bengaluru", "Remote (India)"]
    )
    prefs.setdefault("remote_preference", "include_remote")
    prefs.setdefault("employment_types", ["fulltime", "internship"])
    prefs.setdefault("expected_salary", "")
    prefs.setdefault("min_matching_score", 70)
    prefs.setdefault("default_freshness_hours", 24)
    prefs.setdefault("enabled_platforms", ["linkedin", "naukri", "indeed"])
    prefs.setdefault("excluded_companies", [])
    prefs.setdefault(
        "excluded_titles",
        [
            "Senior Software Engineer",
            "Lead Developer",
            "Principal Engineer",
            "Staff Engineer",
            "Engineering Manager",
            "Software Architect",
        ],
    )
    prefs.setdefault(
        "excluded_keywords",
        ["sales", "bpo", "telecaller", "customer support"],
    )
    return prefs


def get_default_weights(config_path: str | Path | None = None) -> dict[str, int]:
    raw = load_raw_config(config_path)
    weights = dict(DEFAULT_WEIGHTS)
    cfg_weights = raw.get("matching_weights", {})
    for k in DEFAULT_WEIGHTS:
        if k in cfg_weights:
            weights[k] = int(cfg_weights[k])
    return weights


def get_default_schedule(config_path: str | Path | None = None) -> dict[str, Any]:
    raw = load_raw_config(config_path)
    sched = dict(raw.get("scheduling", {}))
    sched.setdefault("enabled", False)
    sched.setdefault("frequency", "daily")
    sched.setdefault("run_time", "09:00")
    sched.setdefault("email_enabled", False)
    sched.setdefault("smtp_host", "")
    sched.setdefault("smtp_port", 587)
    sched.setdefault("smtp_user", "")
    sched.setdefault("recipient_email", "")
    return sched
