"""Create both database files (and tables) from the command line.

Run from clinic/:
    python scripts/init_db.py
Or use the Flask command instead:
    flask --app run init-db
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from clinic_app import create_app  # noqa: E402
from clinic_app.db import init_databases  # noqa: E402

if __name__ == "__main__":
    app = create_app()
    init_databases(app)
    print("Databases ready in:", app.instance_path)
    print(" -", app.config["APP_DB_FILENAME"])
    print(" -", app.config["AUDIT_DB_FILENAME"])
