from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from services.notification_service import send_email_digest
from services.profile_service import ProfileService
from services.search_service import SearchManager

logger = logging.getLogger("jobspy.scheduler")


class DiscoveryScheduler:
    """
    Optional local scheduler for incremental periodic discovery & email digests.
    Disabled by default unless enabled in Settings / SQLite preferences.
    """

    def __init__(self, db_path: str | Path = "output/jobs.db") -> None:
        self.db_path = Path(db_path)
        self.search_manager = SearchManager(self.db_path)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_run_date: str | None = None
        self._last_checked_at: str | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name="jobspy-scheduler"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def status(self) -> dict[str, Any]:
        ps = ProfileService(self.db_path)
        sched = ps.get_preferences().get("schedule_config", {})
        return {
            "scheduler_running": bool(self._thread and self._thread.is_alive()),
            "enabled": bool(sched.get("enabled", False)),
            "frequency": sched.get("frequency", "daily"),
            "run_time": sched.get("run_time", "09:00"),
            "last_run_date": self._last_run_date,
            "last_checked_at": self._last_checked_at,
        }

    def trigger_incremental_now(self) -> dict[str, Any]:
        ps = ProfileService(self.db_path)
        prefs = ps.get_preferences()
        sched = prefs.get("schedule_config", {})
        before_ts = datetime.now(timezone.utc).isoformat()
        run = self.search_manager.start_run(
            platforms=prefs.get("enabled_platforms"),
            categories=prefs.get("preferred_categories"),
            hours_old=int(prefs.get("default_freshness_hours", 24)),
            min_score=int(prefs.get("min_matching_score", 70)),
            trigger_type="scheduled",
        )
        # Wait asynchronously in helper thread to send digest when finished
        if sched.get("email_enabled"):
            threading.Thread(
                target=self._wait_and_notify,
                args=(
                    run["id"],
                    before_ts,
                    sched,
                    int(prefs.get("min_matching_score", 70)),
                ),
                daemon=True,
            ).start()
        return run

    def _wait_and_notify(
        self, run_id: str, since_iso: str, sched: dict[str, Any], min_score: int
    ) -> None:
        while not self._stop_event.is_set():
            run = self.search_manager.get_run(run_id)
            if not run or run["status"] in ("completed", "cancelled", "failed"):
                break
            self._stop_event.wait(timeout=3.0)

        with sqlite3.connect(str(self.db_path), timeout=15.0) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT * FROM jobs
                WHERE first_seen_at >= ? AND relevance_score >= ?
                ORDER BY relevance_score DESC
                """,
                (since_iso, min_score),
            ).fetchall()
            new_jobs = [dict(r) for r in rows]
        ok, msg = send_email_digest(sched, new_jobs)
        logger.info("Scheduled digest result (%s): %s", ok, msg)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                now = datetime.now()
                self._last_checked_at = now.isoformat()
                ps = ProfileService(self.db_path)
                sched = ps.get_preferences().get("schedule_config", {})
                if sched.get("enabled"):
                    target_hm = str(sched.get("run_time") or "09:00")
                    today_str = now.strftime("%Y-%m-%d")
                    if (
                        now.strftime("%H:%M") == target_hm
                        and self._last_run_date != today_str
                        and not self.search_manager.has_active_run()
                    ):
                        self._last_run_date = today_str
                        self.trigger_incremental_now()
            except Exception as exc:
                logger.warning("Scheduler loop error: %s", exc)
            self._stop_event.wait(timeout=45.0)
