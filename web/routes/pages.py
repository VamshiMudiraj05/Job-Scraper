from __future__ import annotations

from pathlib import Path

from flask import Blueprint, render_template, send_from_directory

pages_bp = Blueprint("pages", __name__)


@pages_bp.route("/")
def index():
    return render_template("index.html")


@pages_bp.route("/assets/<path:filename>")
def serve_assets(filename: str):
    assets_dir = Path(__file__).resolve().parent.parent.parent / "ui design" / "assets"
    return send_from_directory(assets_dir, filename)
