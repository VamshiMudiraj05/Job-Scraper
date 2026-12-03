from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jobspy import scrape_jobs
from jobspy.model import Country
from jobspy.storage import JobDatabase
from migrations.schema_v2 import run_migrations
from services.config_service import deduplicate_terms
from services.platform_health_service import PlatformHealthService
from services.profile_service import ProfileService
from services.validation_service import normalize_url

logger = logging.getLogger("jobspy.search_service")


class SearchManager:
    """
    Thread-safe background search task orchestrator with persistent SQLite history,
    real-time progress tracking, duplicate-run prevention, and cooperative cancellation.
    """

    def __init__(self, db_path: str | Path = "output/jobs.db") -> None:
        self.db_path = Path(db_path)
        run_migrations(self.db_path)
        self._lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._platform_status: dict[str, dict[str, dict[str, Any]]] = {}
        self._stage: dict[str, str] = {}

    def _emit_event(
        self, run_id: str, level: str, message: str, stage: str | None = None
    ) -> None:
        if stage is not None:
            self._stage[run_id] = stage
        entry = {
            "ts": datetime.now(timezone.utc).strftime("%H:%M:%S"),
            "level": level,
            "message": message,
        }
        buf = self._events.setdefault(run_id, [])
        buf.append(entry)
        if len(buf) > 120:
            del buf[:-120]

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=20.0)
        conn.row_factory = sqlite3.Row
        return conn

    def has_active_run(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM search_runs WHERE status IN ('queued', 'running') ORDER BY started_at DESC LIMIT 1"
            ).fetchone()
            return self._format_run(row) if row else None

    def start_run(
        self,
        platforms: list[str] | None = None,
        categories: list[str] | None = None,
        roles: list[str] | None = None,
        locations: list[str] | None = None,
        hours_old: int | None = None,
        is_remote: bool = False,
        fresher_only: bool = False,
        entry_level_only: bool = True,
        min_score: int | None = None,
        results_wanted: int = 15,
        job_type: str | None = None,
        fetch_description: bool = False,
        keyword_filter: str = "",
        trigger_type: str = "manual",
        delay_between_queries: float = 1.0,
    ) -> dict[str, Any]:
        """Create and launch a background search run."""
        with self._lock:
            active = self.has_active_run()
            if (
                active
                and active["id"] in self._threads
                and self._threads[active["id"]].is_alive()
            ):
                raise RuntimeError(
                    f"Search run '{active['id']}' is already in progress. Cancel it or wait for completion."
                )

            ps = ProfileService(self.db_path)
            prefs = ps.get_preferences()
            eff_cats = ps.get_effective_categories()

            selected_platforms = platforms or prefs.get(
                "enabled_platforms", ["linkedin", "naukri", "indeed"]
            )
            selected_platforms = [
                p.strip().lower() for p in selected_platforms if p and p.strip()
            ]
            if not selected_platforms:
                selected_platforms = ["linkedin"]

            selected_cats = categories or []
            resolved_roles: list[str] = list(roles or [])
            if not resolved_roles and selected_cats:
                for ck in selected_cats:
                    if ck == "all":
                        for cval in eff_cats.values():
                            resolved_roles.extend(cval["roles"])
                    elif ck in ("development", "data"):
                        for cval in eff_cats.values():
                            if cval["track"] == ck:
                                resolved_roles.extend(cval["roles"])
                    elif ck in eff_cats:
                        resolved_roles.extend(eff_cats[ck]["roles"])
            if not resolved_roles:
                resolved_roles = list(prefs.get("target_roles", ["Software Engineer"]))

            if keyword_filter.strip():
                kw = keyword_filter.strip().lower()
                filtered = [r for r in resolved_roles if kw in r.lower()]
                resolved_roles = filtered if filtered else [keyword_filter.strip()]

            resolved_roles = deduplicate_terms(resolved_roles)

            resolved_locs = locations or [
                loc
                for loc in prefs.get(
                    "preferred_locations", ["Hyderabad, Telangana, India"]
                )
                if "remote" not in loc.lower()
            ]
            if not resolved_locs:
                resolved_locs = ["Hyderabad, Telangana, India"]

            eff_hours = (
                hours_old
                if hours_old is not None
                else int(prefs.get("default_freshness_hours", 24))
            )
            eff_min_score = (
                min_score
                if min_score is not None
                else int(prefs.get("min_matching_score", 70))
            )

            run_id = f"run-{uuid.uuid4().hex[:10]}"
            now_iso = datetime.now(timezone.utc).isoformat()
            total_tasks = len(resolved_roles) * len(resolved_locs)
            filters_payload = {
                "locations": resolved_locs,
                "hours_old": eff_hours,
                "is_remote": is_remote,
                "fresher_only": fresher_only,
                "entry_level_only": entry_level_only,
                "min_score": eff_min_score,
                "results_wanted": results_wanted,
                "job_type": job_type,
                "fetch_description": fetch_description,
                "delay_between_queries": delay_between_queries,
            }

            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO search_runs (
                        id, status, trigger_type, selected_platforms_json,
                        selected_categories_json, selected_roles_json, filters_json,
                        total_tasks, completed_tasks, failed_tasks,
                        started_at
                    ) VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, 0, 0, ?)
                    """,
                    (
                        run_id,
                        trigger_type,
                        json.dumps(selected_platforms),
                        json.dumps(selected_cats),
                        json.dumps(resolved_roles),
                        json.dumps(filters_payload),
                        total_tasks,
                        now_iso,
                    ),
                )
                conn.commit()

            cancel_ev = threading.Event()
            self._cancel_events[run_id] = cancel_ev

            worker = threading.Thread(
                target=self._execute_run,
                args=(
                    run_id,
                    selected_platforms,
                    resolved_roles,
                    resolved_locs,
                    filters_payload,
                    cancel_ev,
                ),
                daemon=True,
                name=f"jobspy-search-{run_id}",
            )
            self._threads[run_id] = worker
            worker.start()

            return self.get_run(run_id) or {"id": run_id, "status": "queued"}

    def cancel_run(self, run_id: str) -> dict[str, Any] | None:
        ev = self._cancel_events.get(run_id)
        if ev:
            ev.set()
        run = self.get_run(run_id)
        if run and run["status"] in ("queued", "running"):
            now_iso = datetime.now(timezone.utc).isoformat()
            with self._connect() as conn:
                conn.execute(
                    "UPDATE search_runs SET status = 'cancelled', finished_at = ? WHERE id = ?",
                    (now_iso, run_id),
                )
                conn.commit()
            return self.get_run(run_id)
        return run

    def _execute_run(
        self,
        run_id: str,
        platforms: list[str],
        roles: list[str],
        locations: list[str],
        filters: dict[str, Any],
        cancel_ev: threading.Event,
    ) -> None:
        started_mono = time.monotonic()
        db = JobDatabase(self.db_path)
        ps = ProfileService(self.db_path)
        health = PlatformHealthService(self.db_path)
        profile = ps.get_profile()
        preferences = ps.get_preferences()
        weights = preferences.get("scoring_weights")

        with self._connect() as conn:
            conn.execute(
                "UPDATE search_runs SET status = 'running' WHERE id = ?", (run_id,)
            )
            conn.commit()

        self._platform_status[run_id] = {
            p: {
                "status": "queued",
                "raw": 0,
                "pages": 0,
                "duration": 0.0,
                "error": None,
            }
            for p in platforms
        }
        self._emit_event(
            run_id,
            "info",
            f"Started search run with {len(roles)} role(s) x {len(locations)} location(s) across {', '.join(platforms)}.",
            stage="querying",
        )

        completed_tasks = 0
        failed_tasks = 0
        pages_retrieved = 0
        raw_discovered = 0
        valid_extracted = 0
        duplicates_detected = 0
        ineligible_excluded = 0
        relevant_found = 0
        errors_agg: dict[str, list[str]] = {}
        warnings_agg: list[str] = []
        delay = float(filters.get("delay_between_queries", 1.0))

        try:
            task_index = 0
            total_tasks = len(roles) * len(locations)
            for role in roles:
                if cancel_ev.is_set():
                    self._emit_event(
                        run_id, "warn", "Search cancelled by user.", stage="cancelled"
                    )
                    break
                for loc in locations:
                    if cancel_ev.is_set():
                        self._emit_event(
                            run_id,
                            "warn",
                            "Search cancelled by user.",
                            stage="cancelled",
                        )
                        break
                    task_index += 1
                    task_start = time.monotonic()
                    task_started_iso = datetime.now(timezone.utc).isoformat()

                    for p in platforms:
                        self._platform_status[run_id][p] = {
                            "status": "searching",
                            "raw": self._platform_status[run_id]
                            .get(p, {})
                            .get("raw", 0),
                            "pages": self._platform_status[run_id]
                            .get(p, {})
                            .get("pages", 0),
                            "duration": 0.0,
                            "error": None,
                        }
                    self._emit_event(
                        run_id,
                        "info",
                        f"[{task_index}/{total_tasks}] Querying '{role}' in '{loc}'...",
                        stage="querying",
                    )

                    with self._connect() as conn:
                        conn.execute(
                            """
                            UPDATE search_runs SET
                                current_platform = ?,
                                current_role = ?,
                                elapsed_seconds = ?
                            WHERE id = ?
                            """,
                            (
                                ", ".join(platforms),
                                f"{role} ({loc})",
                                round(time.monotonic() - started_mono, 2),
                                run_id,
                            ),
                        )
                        conn.commit()

                    try:
                        df = scrape_jobs(
                            site_name=platforms,
                            search_term=role,
                            location=loc,
                            country_indeed=Country.INDIA,
                            is_remote=bool(filters.get("is_remote", False)),
                            results_wanted=int(filters.get("results_wanted", 15)),
                            hours_old=filters.get("hours_old") or None,
                            job_type=filters.get("job_type"),
                            fetch_description=bool(
                                filters.get("fetch_description", False)
                            ),
                            verbose=0,
                        )
                        task_raw = len(df)
                        raw_discovered += task_raw

                        attrs = getattr(df, "attrs", {}) or {}
                        errs = attrs.get("errors", {})
                        warns = attrs.get("warnings", {})
                        tels = attrs.get("telemetry", {})

                        for s, err in errs.items():
                            errors_agg.setdefault(s, []).append(str(err))
                        for s, wlist in warns.items():
                            for w in wlist:
                                if w not in warnings_agg:
                                    warnings_agg.append(f"[{s}] {w}")

                        for s, tel in tels.items():
                            st_cat = str(tel.get("status_category") or "ok")
                            ext_cnt = int(tel.get("valid_records_extracted", 0) or 0)
                            pg_cnt = int(tel.get("pages_retrieved", 0) or 0)
                            dur_sec = float(tel.get("duration_seconds", 0.0) or 0.0)
                            err_msg = tel.get("error_message")
                            pages_retrieved += pg_cnt

                            prev_p = self._platform_status[run_id].get(s, {})
                            self._platform_status[run_id][s] = {
                                "status": st_cat,
                                "raw": int(prev_p.get("raw", 0)) + ext_cnt,
                                "pages": int(prev_p.get("pages", 0)) + pg_cnt,
                                "duration": dur_sec,
                                "error": err_msg,
                            }
                            lvl = (
                                "error"
                                if st_cat
                                in (
                                    "rate_limited",
                                    "auth_required",
                                    "extraction_failed",
                                    "unavailable",
                                )
                                else "info"
                            )
                            detail = (
                                f"{err_msg}"
                                if err_msg
                                else f"{ext_cnt} jobs, {pg_cnt} pages in {dur_sec}s"
                            )
                            self._emit_event(
                                run_id, lvl, f"  • {s.title()} [{st_cat}]: {detail}"
                            )

                            health.record_event(
                                platform=s,
                                status=st_cat,
                                run_id=run_id,
                                jobs_extracted=ext_cnt,
                                duration_seconds=dur_sec,
                                missing_fields=tel.get("missing_fields") or {},
                                error_message=err_msg,
                            )

                        task_valid = 0
                        task_dups = 0
                        task_inelig = 0
                        task_rel = 0

                        if not df.empty:
                            self._emit_event(
                                run_id,
                                "info",
                                f"  • Validating, checking fresher eligibility, deduplicating & scoring {task_raw} job(s)...",
                                stage="scoring",
                            )
                            df = df.copy()
                            df["clean_url"] = df["job_url"].apply(normalize_url)
                            intra_dups = int(
                                df.duplicated(subset=["clean_url"], keep="first").sum()
                            )
                            unique_df = df.drop_duplicates(
                                subset=["clean_url"], keep="first"
                            )
                            stats = db.upsert_jobs(
                                unique_df,
                                min_score=int(filters.get("min_score", 70)),
                                fresher_only=bool(filters.get("fresher_only", False)),
                                entry_level_only=bool(
                                    filters.get("entry_level_only", True)
                                ),
                                profile=profile,
                                preferences=preferences,
                                weights=weights,
                            )
                            task_valid = int(stats["valid_extracted"])
                            task_dups = intra_dups + int(stats["duplicates_merged"])
                            task_inelig = int(stats["ineligible_excluded"])
                            task_rel = int(stats["new_jobs"]) + int(
                                stats["updated_jobs"]
                            )
                            valid_extracted += task_valid
                            duplicates_detected += task_dups
                            ineligible_excluded += task_inelig
                            relevant_found += task_rel
                            self._emit_event(
                                run_id,
                                "success" if task_rel > 0 else "info",
                                f"  • Result: {stats['new_jobs']} new, {stats['updated_jobs']} updated, {task_dups} duplicates, {stats['filtered_low_score']} filtered (<{filters.get('min_score', 70)}% or ineligible).",
                            )

                        task_status = (
                            "failed"
                            if (errs and len(errs) >= len(platforms) and df.empty)
                            else "completed"
                        )
                        if task_status == "failed":
                            failed_tasks += 1
                        else:
                            completed_tasks += 1

                        with self._connect() as conn:
                            conn.execute(
                                """
                                INSERT INTO search_tasks (
                                    run_id, platform, role, location, status,
                                    pages_retrieved, raw_count, valid_count,
                                    duplicate_count, ineligible_count, relevant_count,
                                    error_message, duration_seconds, started_at, finished_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    run_id,
                                    ",".join(platforms),
                                    role,
                                    loc,
                                    task_status,
                                    sum(
                                        int(t.get("pages_retrieved", 0) or 0)
                                        for t in tels.values()
                                    ),
                                    task_raw,
                                    task_valid,
                                    task_dups,
                                    task_inelig,
                                    task_rel,
                                    json.dumps(errs) if errs else None,
                                    round(time.monotonic() - task_start, 2),
                                    task_started_iso,
                                    datetime.now(timezone.utc).isoformat(),
                                ),
                            )
                            conn.commit()
                    except Exception as exc:
                        failed_tasks += 1
                        errors_agg.setdefault("runner", []).append(str(exc))
                        with self._connect() as conn:
                            conn.execute(
                                """
                                INSERT INTO search_tasks (
                                    run_id, platform, role, location, status,
                                    error_category, error_message, duration_seconds,
                                    started_at, finished_at
                                ) VALUES (?, ?, ?, ?, 'failed', 'exception', ?, ?, ?, ?)
                                """,
                                (
                                    run_id,
                                    ",".join(platforms),
                                    role,
                                    loc,
                                    str(exc),
                                    round(time.monotonic() - task_start, 2),
                                    task_started_iso,
                                    datetime.now(timezone.utc).isoformat(),
                                ),
                            )
                            conn.commit()

                    # Update run metrics after each task
                    with self._connect() as conn:
                        conn.execute(
                            """
                            UPDATE search_runs SET
                                completed_tasks = ?,
                                failed_tasks = ?,
                                pages_retrieved = ?,
                                raw_jobs_discovered = ?,
                                valid_jobs_extracted = ?,
                                duplicates_detected = ?,
                                ineligible_excluded = ?,
                                relevant_jobs_found = ?,
                                errors_json = ?,
                                warnings_json = ?,
                                elapsed_seconds = ?
                            WHERE id = ?
                            """,
                            (
                                completed_tasks,
                                failed_tasks,
                                pages_retrieved,
                                raw_discovered,
                                valid_extracted,
                                duplicates_detected,
                                ineligible_excluded,
                                relevant_found,
                                json.dumps(
                                    {
                                        k: list(dict.fromkeys(v))
                                        for k, v in errors_agg.items()
                                    }
                                ),
                                json.dumps(warnings_agg[:30]),
                                round(time.monotonic() - started_mono, 2),
                                run_id,
                            ),
                        )
                        conn.commit()

                    if (
                        task_index < total_tasks
                        and delay > 0
                        and not cancel_ev.is_set()
                    ):
                        self._emit_event(
                            run_id,
                            "info",
                            f"Polite pacing ({delay:.1f}s) before next query...",
                            stage="pacing",
                        )
                        cancel_ev.wait(timeout=delay)

            # Update CSV snapshot
            csv_path = self.db_path.parent / "jobs.csv"
            all_df = db.fetch_all(min_score=int(filters.get("min_score", 70)))
            all_df.to_csv(csv_path, index=False, encoding="utf-8")

            final_status = "cancelled" if cancel_ev.is_set() else "completed"
            if (
                not cancel_ev.is_set()
                and total_tasks > 0
                and failed_tasks == total_tasks
                and completed_tasks == 0
            ):
                final_status = "failed"

            self._emit_event(
                run_id,
                "success" if final_status == "completed" else "warn",
                f"Run {final_status}: {raw_discovered} discovered, {relevant_found} relevant stored, {duplicates_detected} duplicates merged.",
                stage=final_status,
            )

            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE search_runs SET
                        status = ?,
                        current_platform = NULL,
                        current_role = NULL,
                        finished_at = ?,
                        elapsed_seconds = ?
                    WHERE id = ?
                    """,
                    (
                        final_status,
                        datetime.now(timezone.utc).isoformat(),
                        round(time.monotonic() - started_mono, 2),
                        run_id,
                    ),
                )
                conn.commit()
        except Exception as exc:
            logger.exception("Search run %s crashed", run_id)
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE search_runs SET
                        status = 'failed',
                        errors_json = ?,
                        finished_at = ?,
                        elapsed_seconds = ?
                    WHERE id = ?
                    """,
                    (
                        json.dumps({"fatal": [str(exc)]}),
                        datetime.now(timezone.utc).isoformat(),
                        round(time.monotonic() - started_mono, 2),
                        run_id,
                    ),
                )
                conn.commit()
        finally:
            self._cancel_events.pop(run_id, None)

    def _format_run(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        total = int(d.get("total_tasks") or 0)
        done = int(d.get("completed_tasks") or 0) + int(d.get("failed_tasks") or 0)
        elapsed = float(d.get("elapsed_seconds") or 0.0)
        if d["status"] in ("queued", "running") and d.get("started_at"):
            try:
                started_dt = datetime.fromisoformat(str(d["started_at"]))
                elapsed = max(
                    elapsed,
                    round((datetime.now(timezone.utc) - started_dt).total_seconds(), 1),
                )
            except ValueError:
                pass
        return {
            "id": d["id"],
            "status": d["status"],
            "trigger_type": d["trigger_type"],
            "selected_platforms": json.loads(d["selected_platforms_json"] or "[]"),
            "selected_categories": json.loads(d["selected_categories_json"] or "[]"),
            "selected_roles": json.loads(d["selected_roles_json"] or "[]"),
            "filters": json.loads(d["filters_json"] or "{}"),
            "total_tasks": total,
            "completed_tasks": int(d["completed_tasks"] or 0),
            "failed_tasks": int(d["failed_tasks"] or 0),
            "pending_tasks": max(0, total - done),
            "progress_pct": round(done * 100.0 / total, 1) if total > 0 else 0.0,
            "current_platform": d.get("current_platform"),
            "current_role": d.get("current_role"),
            "current_stage": self._stage.get(d["id"], d["status"]),
            "platform_status": self._platform_status.get(d["id"], {}),
            "events": self._events.get(d["id"], [])[-50:],
            "pages_retrieved": int(d["pages_retrieved"] or 0),
            "raw_jobs_discovered": int(d["raw_jobs_discovered"] or 0),
            "valid_jobs_extracted": int(d["valid_jobs_extracted"] or 0),
            "duplicates_detected": int(d["duplicates_detected"] or 0),
            "ineligible_excluded": int(d["ineligible_excluded"] or 0),
            "relevant_jobs_found": int(d["relevant_jobs_found"] or 0),
            "errors": json.loads(d["errors_json"] or "{}"),
            "warnings": json.loads(d["warnings_json"] or "[]"),
            "started_at": d["started_at"],
            "finished_at": d.get("finished_at"),
            "elapsed_seconds": elapsed,
        }

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM search_runs WHERE id = ?", (run_id,)
            ).fetchone()
            if not row:
                return None
            formatted = self._format_run(row)
            tasks = conn.execute(
                "SELECT * FROM search_tasks WHERE run_id = ? ORDER BY id DESC LIMIT 50",
                (run_id,),
            ).fetchall()
            formatted["tasks"] = [dict(t) for t in tasks]
            matches = conn.execute(
                """
                SELECT id, site, title, company, location, relevance_score, eligibility_status
                FROM jobs
                WHERE last_seen_at >= ?
                ORDER BY last_seen_at DESC
                LIMIT 12
                """,
                (row["started_at"],),
            ).fetchall()
            formatted["recent_matches"] = [dict(m) for m in matches]
            return formatted

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM search_runs ORDER BY started_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._format_run(r) for r in rows]
