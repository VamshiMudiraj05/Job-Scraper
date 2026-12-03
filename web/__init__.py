"""Modular Flask web layer for Job Scraper India."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Flask

from jobspy.storage import JobDatabase
from services.application_service import ApplicationService
from services.platform_health_service import PlatformHealthService
from services.profile_service import ProfileService
from services.scheduler_service import DiscoveryScheduler
from services.search_service import SearchManager
from web.routes import register_blueprints


def create_app(
    db_path: str | Path = "output/jobs.db",
    start_scheduler: bool = False,
) -> Flask:
    pkg_dir = Path(__file__).resolve().parent
    app = Flask(
        __name__,
        template_folder=str(pkg_dir / "templates"),
        static_folder=str(pkg_dir / "static"),
    )

    resolved_db = Path(db_path)
    services: dict[str, Any] = {
        "db_path": resolved_db,
        "db": JobDatabase(resolved_db),
        "profile": ProfileService(resolved_db),
        "applications": ApplicationService(resolved_db),
        "health": PlatformHealthService(resolved_db),
        "search": SearchManager(resolved_db),
        "scheduler": DiscoveryScheduler(resolved_db),
    }
    app.extensions["jobspy"] = services

    register_blueprints(app)

    if start_scheduler:
        services["scheduler"].start()

    return app
