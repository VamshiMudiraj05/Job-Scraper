from __future__ import annotations

from flask import Flask


def register_blueprints(app: Flask) -> None:
    from web.routes.applications import applications_bp
    from web.routes.integration import integration_bp
    from web.routes.jobs import jobs_bp
    from web.routes.monitoring import monitoring_bp
    from web.routes.pages import pages_bp
    from web.routes.profile import profile_bp
    from web.routes.search import search_bp

    app.register_blueprint(pages_bp)
    app.register_blueprint(jobs_bp)
    app.register_blueprint(search_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(applications_bp)
    app.register_blueprint(monitoring_bp)
    app.register_blueprint(integration_bp)
