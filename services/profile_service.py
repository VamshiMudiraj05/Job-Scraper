from __future__ import annotations

import io
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from migrations.schema_v2 import run_migrations
from services.config_service import (
    get_categories,
    get_default_preferences,
    get_default_profile,
    get_default_schedule,
    get_default_weights,
)
from services.validation_service import SKILL_ALIASES


def extract_text_from_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    parts = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(parts).strip()


def extract_text_from_docx(data: bytes) -> str:
    try:
        import docx  # type: ignore[import-not-found]

        document = docx.Document(io.BytesIO(data))
        return "\n".join(p.text for p in document.paragraphs if p.text.strip())
    except ImportError:
        pass

    # Pure stdlib fallback via word/document.xml
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for p in root.iter():
        if p.tag.endswith("}p"):
            texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
            if texts:
                paragraphs.append("".join(texts))
    return "\n".join(paragraphs).strip()


def parse_resume_bytes(filename: str, data: bytes) -> dict[str, Any]:
    """
    Parse PDF or DOCX resume locally and extract structured candidate info
    for user review before saving. Never fabricates unextracted fields.
    """
    lower = filename.lower()
    if lower.endswith(".pdf"):
        raw_text = extract_text_from_pdf(data)
    elif lower.endswith(".docx"):
        raw_text = extract_text_from_docx(data)
    else:
        raise ValueError("Unsupported resume format. Please upload PDF or DOCX.")

    text_low = raw_text.lower()
    extracted_skills: list[str] = []
    for canonical, aliases in SKILL_ALIASES.items():
        for alias in aliases:
            if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", text_low):
                if canonical not in extracted_skills:
                    extracted_skills.append(canonical)
                break

    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", raw_text)
    email = email_match.group(0) if email_match else None

    # Extract lines under common section headings without inventing data
    def _extract_section_lines(headings: tuple[str, ...], limit: int = 8) -> list[str]:
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        captured: list[str] = []
        in_section = False
        stop_headers = (
            "skills",
            "technical skills",
            "education",
            "projects",
            "experience",
            "internship",
            "certifications",
            "achievements",
            "summary",
        )
        for ln in lines:
            clean_ln = re.sub(r"[:\-]+$", "", ln.strip()).lower()
            if (
                any(clean_ln == h or clean_ln.startswith(h + " ") for h in headings)
                and len(ln) < 45
            ):
                in_section = True
                continue
            if in_section:
                if (
                    any(
                        clean_ln == sh or clean_ln.startswith(sh + ":")
                        for sh in stop_headers
                    )
                    and len(ln) < 40
                ):
                    break
                captured.append(ln)
                if len(captured) >= limit:
                    break
        return captured

    education = _extract_section_lines(("education", "academic"))
    projects = _extract_section_lines(("projects", "key projects", "academic projects"))
    experience = _extract_section_lines(
        ("experience", "work experience", "internships", "internship")
    )
    certifications = _extract_section_lines(
        ("certifications", "certificates", "licenses")
    )

    return {
        "filename": filename,
        "text_length": len(raw_text),
        "email": email,
        "skills": extracted_skills,
        "experience": experience,
        "projects": projects,
        "education": education,
        "certifications": certifications,
        "raw_preview": raw_text[:1500],
    }


class ProfileService:
    """SQLite-backed user profile, preferences, and category configuration manager."""

    def __init__(self, db_path: str | Path = "output/jobs.db") -> None:
        self.db_path = Path(db_path)
        run_migrations(self.db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=20.0)
        conn.row_factory = sqlite3.Row
        return conn

    def get_profile(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM user_profiles WHERE id = 1").fetchone()
            if not row:
                return get_default_profile()
            return {
                "name": row["name"] or "",
                "email": row["email"] or "",
                "experience_years": row["experience_years"],
                "experience_label": row["experience_label"] or "Fresher / 0-1 year",
                "graduation_year": row["graduation_year"],
                "skills": json.loads(row["skills_json"] or "[]"),
                "resume_filename": row["resume_filename"],
                "resume_parsed": json.loads(row["resume_parsed_json"])
                if row["resume_parsed_json"]
                else None,
                "resume_updated_at": row["resume_updated_at"],
                "updated_at": row["updated_at"],
            }

    def update_profile(self, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.get_profile()
        now_iso = datetime.now(timezone.utc).isoformat()
        skills = payload.get("skills", current["skills"])
        if isinstance(skills, str):
            skills = [s.strip() for s in skills.split(",") if s.strip()]
        skills = list(dict.fromkeys(str(s).strip() for s in skills if str(s).strip()))

        resume_parsed = payload.get("resume_parsed", current.get("resume_parsed"))
        resume_filename = payload.get("resume_filename", current.get("resume_filename"))
        resume_updated_at = (
            now_iso if "resume_parsed" in payload else current.get("resume_updated_at")
        )

        raw_grad = payload.get("graduation_year", current.get("graduation_year"))
        grad_year = int(raw_grad) if raw_grad not in (None, "", "null") else None

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE user_profiles SET
                    name = ?,
                    email = ?,
                    experience_years = ?,
                    experience_label = ?,
                    graduation_year = ?,
                    skills_json = ?,
                    resume_filename = ?,
                    resume_parsed_json = ?,
                    resume_updated_at = ?,
                    updated_at = ?
                WHERE id = 1
                """,
                (
                    str(payload.get("name", current["name"])).strip(),
                    str(payload.get("email", current["email"])).strip(),
                    float(payload.get("experience_years", current["experience_years"])),
                    str(
                        payload.get("experience_label", current["experience_label"])
                    ).strip(),
                    grad_year,
                    json.dumps(skills),
                    resume_filename,
                    json.dumps(resume_parsed) if resume_parsed is not None else None,
                    resume_updated_at,
                    now_iso,
                ),
            )
            conn.commit()
        return self.get_profile()

    def get_preferences(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM user_preferences WHERE id = 1").fetchone()
            if not row:
                prefs = get_default_preferences()
                prefs["scoring_weights"] = get_default_weights()
                prefs["ai_config"] = {
                    "enabled": False,
                    "provider": "none",
                    "send_resume_externally": False,
                }
                prefs["schedule_config"] = get_default_schedule()
                prefs["custom_categories"] = None
                return prefs
            return {
                "target_roles": json.loads(row["target_roles_json"] or "[]"),
                "preferred_categories": json.loads(
                    row["preferred_categories_json"] or "[]"
                ),
                "preferred_locations": json.loads(
                    row["preferred_locations_json"] or "[]"
                ),
                "remote_preference": row["remote_preference"] or "include_remote",
                "employment_types": json.loads(row["employment_types_json"] or "[]"),
                "expected_salary": row["expected_salary"] or "",
                "min_matching_score": int(row["min_matching_score"] or 70),
                "default_freshness_hours": int(row["default_freshness_hours"] or 24),
                "enabled_platforms": json.loads(row["enabled_platforms_json"] or "[]"),
                "excluded_companies": json.loads(
                    row["excluded_companies_json"] or "[]"
                ),
                "excluded_titles": json.loads(row["excluded_titles_json"] or "[]"),
                "excluded_keywords": json.loads(row["excluded_keywords_json"] or "[]"),
                "scoring_weights": json.loads(row["scoring_weights_json"] or "{}"),
                "ai_config": json.loads(row["ai_config_json"] or "{}"),
                "schedule_config": json.loads(row["schedule_config_json"] or "{}"),
                "custom_categories": json.loads(row["custom_categories_json"])
                if row["custom_categories_json"]
                else None,
                "updated_at": row["updated_at"],
            }

    def update_preferences(self, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.get_preferences()
        now_iso = datetime.now(timezone.utc).isoformat()

        def _list_field(key: str) -> list[str]:
            val = payload.get(key, current.get(key, []))
            if isinstance(val, str):
                return [x.strip() for x in val.split(",") if x.strip()]
            return [str(x).strip() for x in (val or []) if str(x).strip()]

        weights = payload.get(
            "scoring_weights", current.get("scoring_weights", get_default_weights())
        )
        if isinstance(weights, dict):
            weights = {
                k: int(weights.get(k, v)) for k, v in get_default_weights().items()
            }

        ai_cfg = payload.get("ai_config", current.get("ai_config", {}))
        sched_cfg = payload.get("schedule_config", current.get("schedule_config", {}))
        custom_cats = payload.get("custom_categories", current.get("custom_categories"))

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE user_preferences SET
                    target_roles_json = ?,
                    preferred_categories_json = ?,
                    preferred_locations_json = ?,
                    remote_preference = ?,
                    employment_types_json = ?,
                    expected_salary = ?,
                    min_matching_score = ?,
                    default_freshness_hours = ?,
                    enabled_platforms_json = ?,
                    excluded_companies_json = ?,
                    excluded_titles_json = ?,
                    excluded_keywords_json = ?,
                    scoring_weights_json = ?,
                    ai_config_json = ?,
                    schedule_config_json = ?,
                    custom_categories_json = ?,
                    updated_at = ?
                WHERE id = 1
                """,
                (
                    json.dumps(_list_field("target_roles")),
                    json.dumps(_list_field("preferred_categories")),
                    json.dumps(_list_field("preferred_locations")),
                    str(
                        payload.get(
                            "remote_preference",
                            current.get("remote_preference", "include_remote"),
                        )
                    ),
                    json.dumps(_list_field("employment_types")),
                    str(
                        payload.get(
                            "expected_salary", current.get("expected_salary", "")
                        )
                    ),
                    int(
                        payload.get(
                            "min_matching_score", current.get("min_matching_score", 70)
                        )
                    ),
                    int(
                        payload.get(
                            "default_freshness_hours",
                            current.get("default_freshness_hours", 24),
                        )
                    ),
                    json.dumps(_list_field("enabled_platforms")),
                    json.dumps(_list_field("excluded_companies")),
                    json.dumps(_list_field("excluded_titles")),
                    json.dumps(_list_field("excluded_keywords")),
                    json.dumps(weights),
                    json.dumps(ai_cfg),
                    json.dumps(sched_cfg),
                    json.dumps(custom_cats) if custom_cats is not None else None,
                    now_iso,
                ),
            )
            conn.commit()
        return self.get_preferences()

    def get_effective_categories(self) -> dict[str, dict[str, Any]]:
        prefs = self.get_preferences()
        cats = get_categories(custom_categories=prefs.get("custom_categories"))
        return {
            key: {
                "key": cat.key,
                "label": cat.label,
                "track": cat.track,
                "roles": cat.roles,
            }
            for key, cat in cats.items()
        }

    def update_categories(
        self, categories_payload: dict[str, Any]
    ) -> dict[str, dict[str, Any]]:
        cleaned: dict[str, dict[str, Any]] = {}
        for key, val in categories_payload.items():
            if not isinstance(val, dict):
                continue
            roles = list(
                dict.fromkeys(
                    str(r).strip() for r in (val.get("roles") or []) if str(r).strip()
                )
            )
            cleaned[key] = {
                "label": str(val.get("label") or key.replace("_", " ").title()).strip(),
                "track": str(val.get("track") or "development").strip(),
                "roles": roles,
            }
        self.update_preferences({"custom_categories": cleaned})
        return self.get_effective_categories()
