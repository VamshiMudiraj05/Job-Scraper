import io
import time
import zipfile
from unittest.mock import patch

import pandas as pd

from web import create_app


def _make_sample_docx_bytes(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body>"
            "</w:document>"
        )
        zf.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_flask_api_endpoints_and_workflow(tmp_path):
    db_path = tmp_path / "web_test.db"
    app = create_app(db_path=db_path, start_scheduler=False)
    client = app.test_client()

    # 1. Index & summary & categories
    assert client.get("/").status_code == 200
    assert client.get("/api/dashboard-summary").status_code == 200
    cats = client.get("/api/categories").get_json()
    assert "java_development" in cats
    assert "artificial_intelligence" in cats

    # 2. Profile & preferences persistence
    prof = client.get("/api/profile").get_json()
    assert "Java" in prof["skills"]
    upd = client.put(
        "/api/profile",
        json={
            "name": "Vamshi",
            "experience_years": 0.5,
            "skills": ["Java", "Spring Boot", "Python"],
        },
    ).get_json()
    assert upd["name"] == "Vamshi"

    # 3. Resume parse (DOCX) & apply
    docx_bytes = _make_sample_docx_bytes(
        "Skills: Java, Spring Boot, Python, React.js, MySQL, Git"
    )
    parse_res = client.post(
        "/api/resume/parse",
        data={"file": (io.BytesIO(docx_bytes), "resume.docx")},
        content_type="multipart/form-data",
    )
    assert parse_res.status_code == 200
    parsed = parse_res.get_json()
    assert "Java" in parsed["skills"]

    # 4. Seed DB & test jobs/pagination/applications/integration/export/evaluation
    db = app.extensions["jobspy"]["db"]
    db.upsert_jobs(
        pd.DataFrame(
            [
                {
                    "id": "nk-901",
                    "site": "naukri",
                    "job_url": "https://www.naukri.com/job-listings-901",
                    "title": "Java Developer",
                    "company": "FinServe",
                    "location": "Hyderabad, Telangana, India",
                    "description": "Freshers can apply. Java, Spring Boot, MySQL.",
                }
            ]
        ),
        min_score=70,
    )

    paginated = client.get("/api/jobs?paginated=1&min_score=0").get_json()
    assert paginated["total"] == 1
    assert client.get("/api/jobs/nk-901").status_code == 200
    assert client.get("/api/export-csv").status_code == 200

    # Job with unknown date_posted must NOT appear under Last 24 Hours filter
    unknown_date_res = client.get(
        "/api/jobs?paginated=1&min_score=0&hours_old=24"
    ).get_json()
    assert unknown_date_res["total"] == 0

    # Application tracking & integration API
    assert (
        client.put("/api/applications/nk-901", json={"status": "saved"}).status_code
        == 200
    )
    cand = client.get("/api/v1/integration/naukri/candidates").get_json()
    assert cand["count"] == 1
    assert (
        client.post(
            "/api/v1/integration/applications/nk-901/confirm",
            json={"user_confirmed": False},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/integration/applications/nk-901/confirm",
            json={"user_confirmed": True, "status": "applied"},
        ).status_code
        == 200
    )

    # Benchmark evaluation endpoint
    ev_res = client.post("/api/evaluation/run", json={})
    assert ev_res.status_code == 200
    ev_data = ev_res.get_json()
    assert ev_data["sample_size"] >= 15
    assert ev_data["overall"]["title_accuracy_pct"] >= 95.0

    # Platform health
    assert client.get("/api/platform-health").status_code == 200

    # Database reset requires confirm=True, preserves profile on jobs_only, and wipes on full
    assert (
        client.post("/api/database/reset", json={"mode": "jobs_only"}).status_code
        == 400
    )
    res_jobs_only = client.post(
        "/api/database/reset", json={"mode": "jobs_only", "confirm": True}
    )
    assert res_jobs_only.status_code == 200
    assert res_jobs_only.get_json()["remaining_jobs"] == 0
    assert client.get("/api/profile").get_json()["name"] == "Vamshi"

    res_full = client.post(
        "/api/database/reset", json={"mode": "full", "confirm": True}
    )
    assert res_full.status_code == 200
    assert res_full.get_json()["remaining_jobs"] == 0
    assert client.get("/api/profile").get_json()["name"] == ""


def test_background_search_run_progress_and_cancellation(tmp_path):
    db_path = tmp_path / "bg_test.db"
    app = create_app(db_path=db_path, start_scheduler=False)
    client = app.test_client()

    mock_df = pd.DataFrame(
        [
            {
                "id": "li-555",
                "site": "linkedin",
                "job_url": "https://www.linkedin.com/jobs/view/555",
                "title": "Associate Software Engineer",
                "company": "TechLabs",
                "location": "Hyderabad, Telangana, India",
                "description": "Freshers can apply. Java, Python, React.js.",
                "work_from_home_type": float("nan"),
                "experience_range": float("nan"),
                "skills": float("nan"),
                "min_amount": float("nan"),
                "is_remote": float("nan"),
            },
            {
                "id": "in-556",
                "site": "indeed",
                "job_url": "https://in.indeed.com/viewjob?jk=556",
                "title": "Java Developer",
                "company": "AppHub",
                "location": "Hyderabad, Telangana, India",
                "description": "0-1 year Java Spring Boot MySQL.",
                "work_from_home_type": "Work from office",
                "experience_range": None,
                "skills": None,
                "min_amount": None,
                "is_remote": False,
            },
        ]
    )
    mock_df.attrs = {
        "errors": {},
        "warnings": {},
        "telemetry": {
            "linkedin": {
                "status_category": "ok",
                "pages_retrieved": 1,
                "valid_records_extracted": 1,
                "duration_seconds": 0.1,
                "missing_fields": {},
            }
        },
    }

    with patch("services.search_service.scrape_jobs", return_value=mock_df):
        res = client.post(
            "/api/search-runs",
            json={
                "platforms": ["linkedin"],
                "roles": ["Associate Software Engineer"],
                "locations": ["Hyderabad, Telangana, India"],
            },
        )
        assert res.status_code == 202
        run_id = res.get_json()["id"]

        # Wait briefly for thread completion
        for _ in range(30):
            r = client.get(f"/api/search-runs/{run_id}").get_json()
            if r["status"] in ("completed", "cancelled", "failed"):
                break
            time.sleep(0.1)

        final_run = client.get(f"/api/search-runs/{run_id}").get_json()
        assert final_run["status"] == "completed"
        assert final_run["relevant_jobs_found"] == 2
        assert final_run["pages_retrieved"] == 1
        assert len(final_run["events"]) >= 2
        assert "linkedin" in final_run["platform_status"]
        assert len(final_run["recent_matches"]) >= 1


def test_mcp_server_and_service_tools(tmp_path):
    import importlib
    import importlib.util
    import sys
    import types

    db_path = tmp_path / "mcp_test.db"
    app = create_app(db_path=db_path, start_scheduler=False)
    app.extensions["jobspy"]["db"].upsert_jobs(
        pd.DataFrame(
            [
                {
                    "id": "li-mcp-1",
                    "site": "linkedin",
                    "job_url": "https://www.linkedin.com/jobs/view/991",
                    "title": "Java Developer",
                    "company": "Acme",
                    "location": "Hyderabad, Telangana, India",
                    "description": "Freshers can apply. Java, Spring Boot, MySQL.",
                }
            ]
        ),
        min_score=70,
    )
    app.extensions["jobspy"]["applications"].upsert_application(
        "li-mcp-1", {"status": "saved", "notes": "Check soon"}
    )

    try:
        has_mcp = importlib.util.find_spec("mcp.server.mcpserver") is not None
    except ModuleNotFoundError:
        has_mcp = False
    if not has_mcp:
        # Stub optional mcp SDK types so tool registration and handlers are verified without PyPI mcp
        mcp_mod = types.ModuleType("mcp")
        srv_mod = types.ModuleType("mcp.server")
        ms_mod = types.ModuleType("mcp.server.mcpserver")
        exc_mod = types.ModuleType("mcp.server.mcpserver.exceptions")
        types_mod = types.ModuleType("mcp.types")

        class _FakeMCPServer:
            def __init__(self, name, instructions="", version=""):
                self.name = name
                self.tools = []

            def add_tool(self, fn, title="", description="", annotations=None):
                self.tools.append(types.SimpleNamespace(name=fn.__name__, fn=fn))

        class _ToolError(Exception):
            pass

        class _CallToolResult:
            def __init__(self, content, structured_content=None):
                self.content = content
                self.structured_content = structured_content

        class _TextContent:
            def __init__(self, type="text", text=""):
                self.type = type
                self.text = text

        class _ToolAnnotations:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        ms_mod.MCPServer = _FakeMCPServer
        exc_mod.ToolError = _ToolError
        types_mod.CallToolResult = _CallToolResult
        types_mod.TextContent = _TextContent
        types_mod.ToolAnnotations = _ToolAnnotations

        sys.modules["mcp"] = mcp_mod
        sys.modules["mcp.server"] = srv_mod
        sys.modules["mcp.server.mcpserver"] = ms_mod
        sys.modules["mcp.server.mcpserver.exceptions"] = exc_mod
        sys.modules["mcp.types"] = types_mod

    import jobspy.mcp as mcp_module

    mcp_module = importlib.reload(mcp_module)
    srv = mcp_module.server()
    if has_mcp:
        tool_names = {t.name for t in srv._tool_manager.list_tools()}
    else:
        tool_names = {t.name for t in srv.tools}

    assert {
        "search_jobs",
        "get_job_details",
        "search_saved_jobs",
        "get_matching_explanation",
        "get_application_status",
        "get_search_run_status",
        "get_platform_health",
    }.issubset(tool_names)

    saved_res = mcp_module.search_saved_jobs(status="saved", db_path=str(db_path))
    assert saved_res.structured_content["count"] == 1
    expl_res = mcp_module.get_matching_explanation("li-mcp-1", db_path=str(db_path))
    assert expl_res.structured_content["relevance_score"] >= 70
    status_res = mcp_module.get_application_status("li-mcp-1", db_path=str(db_path))
    assert status_res.structured_content["application"]["status"] == "saved"
    health_res = mcp_module.get_platform_health(db_path=str(db_path))
    assert "linkedin" in health_res.structured_content
