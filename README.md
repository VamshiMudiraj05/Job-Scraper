# Job Scraper India: LinkedIn-First Job Discovery & Dashboard

A high-performance job discovery platform and local web dashboard tailored for finding software development, data science, and AI opportunities in **Hyderabad, Telangana, India**, with support for nationwide Indian tech hubs.

Built upon the open-source **JobSpy** core libraries, this tool provides customized enhancements for India, automated multi-query discovery, SQLite incremental deduplication, fresher classification, and a local web dashboard.

---

## 🌟 Key Features

- **Multi-Source Scraping:**
  - **LinkedIn:** Guest API with pagination, exponential backoff, remote and job-type filters.
  - **Naukri:** Scrapes India's leading job portal with India-specific role indexing.
  - **Indeed:** Configured specifically for `in.indeed.com`.
- **Local Web Dashboard (`app.py`):**
  - Interactive Flask-based dashboard served locally at `http://127.0.0.1:5000`.
  - One-click track filters: **`[💻 Development]`** (27 roles) and **`[📊 Data & AI]`** (34 roles).
  - Search, filter, inspect, and export job opportunities directly from the browser.
- **Intelligent Scoring & Filtering:**
  - Relevance score ($\ge 70$) engine based on title matching, domain skills, and technical focus.
  - Non-technical role exclusions (filters out sales, BPO, HR, marketing, IT helpdesk).
  - Fresher classifier (*Confirmed Fresher*, *Likely Fresher*, *Experienced*, or *Unknown*).
- **Persistent SQLite Storage (`jobspy/storage.py`):**
  - Incremental duplicate detection across multiple runs.
  - URL tracking parameter stripping (`refId`, `trackingId`, `trk`, `utm_*`).
  - Vacancy hashing based on company, title, and normalized location.
  - Cross-board deduplication preserving links in `alternate_sources`.
- **Model Context Protocol (MCP) Server:**
  - Connect your job search agent directly to Claude Desktop, Cursor, or any MCP client via `jobspy.mcp`.
- **Windows-Ready Out of the Box:**
  - PowerShell (`setup.ps1`, `run.ps1`, `web.ps1`) and Batch scripts (`setup.bat`, `run.bat`, `web.bat`).

---

## 📁 Project Structure

```text
├── app.py                 # Local Flask Web Dashboard & API (http://127.0.0.1:5000)
├── config.yaml            # Discovery configuration (roles, locations, pacing, filters)
├── pyproject.toml         # Python package metadata and dependencies
├── requirements.txt       # Core Python dependencies
├── package.json           # Node/npm scripts for quick execution
│
├── jobspy/                # Core scraping and processing engine
│   ├── cli.py             # Command-line interface
│   ├── discovery.py       # Automated multi-query discovery runner
│   ├── storage.py         # SQLite database and deduplication engine
│   ├── model.py           # Pydantic data schemas
│   ├── mcp.py             # Model Context Protocol (MCP) server
│   ├── linkedin/          # LinkedIn scraper implementation
│   ├── naukri/            # Naukri scraper implementation
│   └── indeed/            # Indeed India scraper implementation
│
├── mcp/                   # Standalone MCP server metadata & configuration
├── tests/                 # Automated test suite (Pytest)
├── ui design/             # Dashboard design assets and previews
│
├── setup.ps1 / setup.bat  # Automated dependency installer scripts
├── run.ps1 / run.bat      # CLI automated discovery launchers
└── web.ps1 / web.bat      # Web dashboard launchers
```

---

## 🚀 Installation & Setup

Ensure you have **Python 3.10+** installed.

### Option 1: Automated Script (Recommended)

In **PowerShell**:
```powershell
.\setup.ps1
```

In **Command Prompt** (or double-click):
```cmd
setup.bat
```

### Option 2: Manual `pip` Installation

```powershell
# Upgrade pip
python -m pip install --upgrade pip

# Install dependencies
python -m pip install -r requirements.txt

# Install package in editable mode
python -m pip install -e . --no-build-isolation
```

### Option 3: Using Poetry

```powershell
poetry install
```

---

## 💻 How to Run

### 1. Launch the Web Dashboard

Start the local Flask dashboard at **`http://127.0.0.1:5000`**:

- **Via PowerShell:**
  ```powershell
  .\web.ps1
  ```
- **Via Python:**
  ```powershell
  python app.py
  ```
- **Via npm:**
  ```cmd
  npm run dev
  ```

---

### 2. Run Automated Discovery (CLI)

Run automated multi-query searches across configured tracks for Hyderabad and India:

- **Via PowerShell:**
  ```powershell
  .\run.ps1
  ```
- **Via Python:**
  ```powershell
  python -m jobspy --discover
  ```

Results are saved to:
- `output/jobs.csv` (CSV export)
- `output/jobs.db` (SQLite database with incremental deduplication)
- An automated Search Completeness Report printed to the console.

---

### 3. Custom Command-Line Queries

#### Search Java Developer roles in Hyderabad on LinkedIn:
```powershell
python -m jobspy "Java Developer" --site linkedin --location Hyderabad -n 20 -o output/java_hyderabad.csv
```

#### Search Full Stack Developer jobs across all 3 portals in Hyderabad:
```powershell
python -m jobspy "Full Stack Developer" --site linkedin,naukri,indeed --location Hyderabad -n 15 --db output/jobs.db
```

#### Search AI / Machine Learning Engineer roles across India:
```powershell
python -m jobspy "AI Engineer" --site linkedin,naukri,indeed --location India -n 25 -o output/ai_india.csv
```

#### Search remote opportunities for Indian candidates:
```powershell
python -m jobspy "Python Developer" --remote --location India --site linkedin,indeed -n 20
```

#### Filter specifically for Fresher / Entry-Level roles:
```powershell
python -m jobspy "Software Engineer" --site linkedin,naukri --location Hyderabad --fresher -n 20
```

---

## 🤖 Model Context Protocol (MCP) Setup

You can run JobSpy as an MCP server for AI coding assistants (such as Claude Desktop or Cursor).

Run the MCP server directly:
```powershell
python -m jobspy.mcp
```

Add to your MCP client configuration (`claude_desktop_config.json`):
```json
{
  "mcpServers": {
    "jobspy": {
      "command": "python",
      "args": ["-m", "jobspy.mcp"]
    }
  }
}
```

Available MCP tools:
- `search_jobs`: Search LinkedIn, Naukri, and Indeed with filters (keywords, location, remote, results count).
- `get_job_details`: Retrieve full descriptions and metadata for discovered jobs.

---

## ⚙️ Configuration (`config.yaml`)

Customize target roles, cities, pacing, and thresholds without changing code in `config.yaml`:

```yaml
sources:
  enabled:
    - linkedin
    - naukri
    - indeed
  primary: linkedin

search:
  country: india
  default_location: "Hyderabad, Telangana, India"
  results_per_query: 15
  fetch_description: false

  locations:
    - "Hyderabad, Telangana, India"
    - "Bengaluru, Karnataka, India"
    - "Pune, Maharashtra, India"

  terms:
    - "Software Engineer"
    - "Full Stack Developer"
    - "Python Developer"
    - "Java Developer"
    - "AI Engineer"

filters:
  remote_only: false
  include_remote: true
  hours_old: 72
  fresher_only: false

pacing:
  delay_between_queries: 2.5
  max_retries: 3

output:
  directory: "output"
  csv_file: "jobs.csv"
  db_file: "jobs.db"
```

---

## 🧪 Testing

Run the automated test suite with Pytest:

```powershell
python -m pytest -v tests
```
*(Or run `npm test`)*

The test suite covers:
- Portal scraping validation (LinkedIn, Naukri, Indeed)
- India & Hyderabad defaults and URL normalization
- SQLite incremental deduplication and vacancy hashing
- Fresher and seniority classification
- 0–100 relevance scoring engine with strict threshold verification

---

## 📄 License & Attribution

This project is licensed under the [MIT License](LICENSE). 

Built upon the open-source [JobSpy](https://github.com/speedyapply/JobSpy) core libraries with enhancements for Indian job discovery, Hyderabad-focused engineering tracks, local SQLite deduplication, automated CLI discovery, and a local web dashboard.
