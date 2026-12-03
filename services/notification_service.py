from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Any


def format_digest_email(jobs: list[dict[str, Any]]) -> str:
    if not jobs:
        return "No new matching jobs discovered in this run."
    lines = [
        f"Job Scraper India Digest: {len(jobs)} Newly Discovered Matching Jobs",
        "=" * 68,
        "",
    ]
    for idx, job in enumerate(jobs[:30], 1):
        lines.extend(
            [
                f"{idx}. {job.get('title')} — {job.get('company') or 'Unknown Company'}",
                f"   Location: {job.get('location') or 'Unknown'} | Platform: {str(job.get('site') or '').title()}",
                f"   Experience: {job.get('experience_range') or job.get('eligibility_status') or 'Needs review'} | Score: {job.get('relevance_score', 0)}/100",
                f"   Apply: {job.get('job_url')}",
                "",
            ]
        )
    return "\n".join(lines)


def send_email_digest(
    schedule_cfg: dict[str, Any],
    jobs: list[dict[str, Any]],
) -> tuple[bool, str]:
    """
    Send optional SMTP email digest using environment password (JOBSPY_SMTP_PASSWORD).
    Never logs credentials or forces paid external services.
    """
    if not schedule_cfg.get("email_enabled"):
        return False, "Email notifications disabled"
    if not jobs:
        return False, "No new matching jobs to notify"

    host = str(schedule_cfg.get("smtp_host") or "").strip()
    port = int(schedule_cfg.get("smtp_port") or 587)
    user = str(schedule_cfg.get("smtp_user") or "").strip()
    recipient = str(schedule_cfg.get("recipient_email") or "").strip()
    password = os.environ.get("JOBSPY_SMTP_PASSWORD", "")

    if not (host and user and recipient and password):
        return (
            False,
            "SMTP configuration incomplete (ensure smtp_host, smtp_user, recipient_email, and JOBSPY_SMTP_PASSWORD env var are set)",
        )

    msg = EmailMessage()
    msg["Subject"] = f"[Job Scraper India] {len(jobs)} New Matching Jobs Found"
    msg["From"] = user
    msg["To"] = recipient
    msg.set_content(format_digest_email(jobs))

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            server.login(user, password)
            server.send_message(msg)
        return True, f"Digest sent to {recipient} ({len(jobs)} jobs)"
    except Exception as exc:
        return False, f"Failed to send digest: {exc}"
