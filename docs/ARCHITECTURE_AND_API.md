# Architecture, Database Schema, and REST API Reference

## 1. Modular Architecture

```text
Job-Scraper/
├── app.py                         # Flask entrypoint (create_app factory + browser launcher)
├── config.yaml                    # Centralized default categories, roles, profile, weights & scheduler defaults
├── jobspy/                        # Core scraping adapters, CLI, storage, and MCP server
│   ├── __init__.py                # Concurrent scrape_jobs() orchestrator + ScrapeTelemetry
│   ├── model.py                   # Pydantic JobPost, ScraperInput, Scraper, ScrapeTelemetry
│   ├── util.py                    # Session/proxy rotation, relative date parsing, backoff
│   ├── linkedin/                  # LinkedIn Guest API adapter
│   ├── naukri/                    # Naukri v3/v4 API adapter
│   ├── indeed/                    # Indeed GraphQL adapter
│   ├── discovery.py               # CLI multi-query discovery runner + completeness report
│   ├── storage.py                 # SQLite JobDatabase facade preserving backwards compatibility
│   ├── cli.py                     # CLI interface
│   └── mcp.py                     # Model Context Protocol server (7 tools)
├── services/                      # Business logic & persistence services
│   ├── config_service.py          # YAML config & role/category deduplication loader
│   ├── validation_service.py      # Normalization, canonical titles, skill & requisition extraction
│   ├── eligibility_service.py     # Experience bounds & candidate eligibility classifier
│   ├── matching_service.py        # Explainable 0-100 deterministic scoring engine
│   ├── deduplication_service.py   # Multi-signal cross-platform duplicate detection
│   ├── availability_service.py    # On-demand description fetch & listing availability verification
│   ├── profile_service.py         # SQLite profile/preferences persistence & PDF/DOCX resume parser
│   ├── application_service.py     # Persistent application tracking workflow
│   ├── search_service.py          # Background task runner, progress tracking & cancellation
│   ├── platform_health_service.py # Per-platform reliability & missing-field telemetry
│   ├── scheduler_service.py       # Optional incremental daily scheduler
│   └── notification_service.py    # Optional SMTP email digest formatter/sender
├── web/                           # Modular Flask UI & REST API blueprints
│   ├── __init__.py                # Flask app factory (create_app)
│   ├── routes/                    # pages, jobs, search, profile, applications, monitoring, integration
│   ├── templates/index.html       # Responsive 8-section workspace + Job Detail Drawer
│   └── static/                    # app.js and styles.css
├── migrations/                    # Versioned SQLite migrations with automatic pre-migration backups
├── evaluation/                    # Benchmark datasets, accuracy metrics, and Markdown/JSON reports
└── tests/                         # Automated unit & API test suite (Pytest)
```

---

## 2. Database Schema & Migrations (`migrations/schema_v2.py`)

Before applying any migration on an existing database, `backup_database()` copies the database to `output/backups/<name>_pre_migration_<timestamp>.db`.

### Tables
- **`schema_migrations`**: Tracks applied schema versions (`version`, `name`, `applied_at`).
- **`jobs`**: Consolidated canonical vacancies with `source_job_id`, `work_mode`, `min_experience_years`, `max_experience_years`, `employment_type`, `required_skills`, `preferred_skills`, `requisition_id`, `eligibility_status`, `eligibility_explanation`, `availability_status`, `last_verified_at`, `raw_evidence`, `dedup_confidence`, `relevance_score`, `score_breakdown`, `first_seen_at`, `last_seen_at`.
- **`job_sources`**: Source-level sighting records per `(site, job_url)` linked to `jobs.id` so original platform links are preserved.
- **`user_profiles`**: Persistent candidate profile (`name`, `email`, `experience_years`, `experience_label`, `graduation_year`, `skills_json`, `resume_filename`, `resume_parsed_json`).
- **`user_preferences`**: Persistent preferences (`target_roles_json`, `preferred_categories_json`, `preferred_locations_json`, `remote_preference`, `employment_types_json`, `min_matching_score`, `default_freshness_hours`, `enabled_platforms_json`, `excluded_*_json`, `scoring_weights_json`, `ai_config_json`, `schedule_config_json`, `custom_categories_json`).
- **`search_runs`** & **`search_tasks`**: Persistent background search runs, progress counters, task breakdown, errors, and timings.
- **`applications`**: Persistent application status (`new`, `saved`, `applied`, `assessment`, `interview`, `offer`, `rejected`, `withdrawn`, `hidden`), `notes`, `applied_at`, `recruiter_name`, `recruiter_contact`, `interview_date`, `follow_up_date`.
- **`platform_health_events`**: Per-platform scrape status events (`ok`, `no_jobs`, `rate_limited`, `auth_required`, `extraction_failed`, `unavailable`, `partial`), duration, and missing-field counts.
- **`evaluation_runs`**: Persisted benchmark evaluation metrics and Markdown reports.

---

## 3. REST API Endpoints

### Discovery & Background Search
- `POST /api/search-runs` — Start background discovery run (`202 Accepted`; `409 Conflict` if a run is active).
- `GET /api/search-runs` — List recent search runs.
- `GET /api/search-runs/<run_id>` — Retrieve live run progress, tasks, counts, errors, and warnings.
- `GET /api/search-runs/<run_id>/stream` — Server-Sent Events (SSE) progress stream.
- `POST /api/search-runs/<run_id>/cancel` — Cooperatively cancel an active search run.

### Jobs & Dashboard
- `GET /api/dashboard-summary` — Aggregate KPIs, platform distribution, and recent runs.
- `GET /api/jobs` — Filterable, sortable, paginated job listings (`min_score`, `site`, `track`, `eligibility`, `availability`, `application_status`, `hours_old`, `location`, `search`, `sort`, `paginated=1`, `page`, `page_size`).
- `GET /api/jobs/<job_id>` — Full job record, source links, score breakdown, and application state.
- `POST /api/jobs/<job_id>/fetch-details` — On-demand description fetch and availability verification.
- `GET /api/export-csv` / `GET /api/export-json` — Download database exports.

### Profile, Preferences, Categories & Resume
- `GET/PUT /api/profile` — Read or update candidate profile.
- `GET/PUT /api/preferences` — Read or update search preferences, weights, and schedule.
- `GET/PUT /api/categories` — Read or customize configurable job categories and roles.
- `POST /api/resume/parse` — Parse uploaded PDF/DOCX resume locally for user review.
- `POST /api/resume/apply` — Persist user-reviewed resume fields to profile.

### Applications, Monitoring & Evaluation
- `GET /api/applications` & `GET /api/applications/stats` — Query tracked jobs and status counts.
- `PUT /api/applications/<job_id>` — Update application status, notes, recruiter details, or dates.
- `GET /api/platform-health` — Platform reliability and data-quality metrics.
- `GET /api/evaluation/reports` & `POST /api/evaluation/run` — Run and view benchmark evaluations.
- `GET /api/scheduler/status` & `POST /api/scheduler/trigger` — Inspect or trigger incremental scheduled discovery.

### Future Naukri Application Agent Integration (`/api/v1/integration`)
- `GET /api/v1/integration/health` — Reports `auto_submit_enabled: false`, `requires_explicit_user_confirmation: true`.
- `GET /api/v1/integration/naukri/candidates` — Returns eligible, high-match, saved Naukri opportunities.
- `GET /api/v1/integration/profile` — Returns sanitized candidate profile/preferences for assisted drafting.
- `POST /api/v1/integration/applications/<job_id>/confirm` — Records application outcome only when `user_confirmed: true`.
