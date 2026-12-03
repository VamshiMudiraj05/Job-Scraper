# Job Scraper India — Multi-Platform Job Discovery, Matching & Application Management System

A modular, SQLite-backed job discovery, eligibility classification, explainable matching, and application management system focused on **Software Development, Data Science, AI, and QA roles across India** (Hyderabad, Bengaluru, and Remote India).

---

## Key Capabilities

- **Multi-Platform Discovery (`jobspy/`):** Independent adapters for **LinkedIn** (Guest API), **Naukri** (`jobapi/v3` & `v4`), and **Indeed** (`in.indeed.com` GraphQL) with controlled retries, exponential backoff, rate-limit detection, and structured `ScrapeTelemetry`.
- **Configurable Categories & Roles (`config.yaml`):** 11 centralized categories (Java Development, Software Engineering, Full Stack, Backend, Frontend, Python, Artificial Intelligence, ML & Data Science, Data Analytics, Graduate & Trainee, Software Testing), editable directly from the Settings tab.
- **Candidate Profile & Eligibility Engine (`services/eligibility_service.py`):** Evaluates experience bounds (`Freshers can apply`, `0–1 yr`, `Up to 2 yrs`, `Minimum 3 yrs`, `preferred but not mandatory`), graduation batch restrictions, and senior exclusions against your configured profile (`Eligible`, `Likely Eligible`, `Needs Review`, `Not Eligible`).
- **Explainable 0–100 Matching Engine (`services/matching_service.py`):** Configurable weights (default: Title `25`, Experience `25`, Technical Skills `25`, Location `10`, Description `10`, Freshness `5`) with mandatory eligibility gating, synonym normalization (`SDE I` ↔ `Software Development Engineer I`), and false-positive guards (`Anti-Money Laundering`, `Sales Engineer`, `Civil Engineer`).
- **Multi-Signal Cross-Platform Deduplication (`services/deduplication_service.py`):** Matches by platform job ID, canonical URL, requisition ID, and company/title/city vacancy key with experience & description similarity checks while preserving all source links in `job_sources`.
- **Background Search & Live Progress (`services/search_service.py`):** Non-blocking background search runs persisted in SQLite (`search_runs`, `search_tasks`), supporting live polling/SSE updates, cooperative cancellation, and duplicate-run prevention.
- **Local Resume Parsing (`services/profile_service.py`):** Parses PDF (`pypdf`) and DOCX resumes locally with an interactive review step before saving to your profile.
- **Persistent Application Tracker (`services/application_service.py`):** Tracks `new`, `saved`, `applied`, `assessment`, `interview`, `offer`, `rejected`, `withdrawn`, and `hidden` statuses alongside notes, recruiter info, and interview/follow-up dates—preserved across future scrapes.
- **Platform Health & Benchmark Evaluation (`services/platform_health_service.py`, `evaluation/metrics.py`):** Tracks platform success rates, parsing/network/rate-limit diagnostics, and measures extraction, eligibility, precision/recall, and duplicate detection metrics against labelled datasets.
- **MCP Server (`jobspy/mcp.py`) & Future Agent API (`/api/v1/integration`):** Preserves `search_jobs` and `get_job_details` while adding tools for saved jobs, matching explanations, application status, search runs, and platform health.

For full module diagrams, database schema details, and REST API endpoints, see [docs/ARCHITECTURE_AND_API.md](docs/ARCHITECTURE_AND_API.md).

---

## Windows Quickstart Installation

Requires **Python 3.10+**.

### Option 1: Automated Setup Script
```powershell
.\setup.ps1
```
*(Or double-click / run `setup.bat` in Command Prompt)*

### Option 2: Manual `pip` Installation
```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e . --no-build-isolation
```

---

## Running the Application

### 1. Start the Web Dashboard
```powershell
python app.py
```
*(Or `.\web.ps1` / `web.bat` / `npm run dev`)*

Open **[http://127.0.0.1:5000](http://127.0.0.1:5000)** in your browser.

### 2. Automated CLI Discovery
```powershell
python -m jobspy --discover
```
*(Or `.\run.ps1` / `run.bat`)*

### 3. Single CLI Query
```powershell
python -m jobspy "Java Developer" --site linkedin,naukri,indeed --location Hyderabad -n 15 --db output/jobs.db --report
```

### 4. MCP Server
```powershell
python -m jobspy.mcp
```

---

## Running Benchmark Accuracy Evaluation & Tests

```powershell
# Run automated unit & API tests
python -m pytest -v tests

# Run code quality checks
python -m ruff check jobspy services web evaluation migrations tests app.py
python -m mypy jobspy services web evaluation migrations

# Run benchmark evaluation from Python
python -c "from evaluation.metrics import evaluate_dataset; r = evaluate_dataset(db_path='output/jobs.db'); print(r['overall'])"
```

---

## Known Platform Limitations

- **LinkedIn Guest API:** Unauthenticated guest searches are capped at 1,000 results per query and enforce IP-level rate limits (`HTTP 429`) or authwalls under heavy request bursts.
- **Naukri API:** May return `HTTP 406` (reCAPTCHA challenge) when request frequency exceeds interactive thresholds or if `nkparam` keys rotate.
- **Indeed GraphQL:** Subject to regional rate limits (`HTTP 403`/`429`) and schema updates.
- **Descriptions & Availability:** Batch discovery fetches search metadata first to minimize rate-limit exposure; use the Job Detail Drawer's **Fetch Description & Verify Availability** button for on-demand verification. Temporary `429`/network errors are recorded as `verification_failed`, never falsely marked `expired`.

---

## License

Licensed under the [MIT License](LICENSE). Built upon the open-source JobSpy core libraries with multi-platform India discovery, eligibility matching, SQLite persistence, and application management enhancements.
