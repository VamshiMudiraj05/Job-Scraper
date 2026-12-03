"""
Job Scraper India — Modular Web Dashboard Entrypoint
Run with: python app.py (or web.ps1 / npm run dev)
Access at: http://127.0.0.1:5000
"""

from __future__ import annotations

import threading
import webbrowser

from web import create_app

app = create_app(db_path="output/jobs.db", start_scheduler=True)

if __name__ == "__main__":
    print("========================================================")
    print("  Job Scraper India Web Dashboard Starting...")
    print("  Open your browser at: http://127.0.0.1:5000")
    print("========================================================")
    threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run(host="127.0.0.1", port=5000, debug=False)
