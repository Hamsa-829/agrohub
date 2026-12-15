"""Create a backup and run AgroHub's additive database initialization.

This script never drops tables or deletes records. It backs up the default
SQLite database when present, then imports the Flask app, whose startup
initialization creates new tables and adds the optional crop image column.
"""
from datetime import datetime
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
raw_url = os.environ.get("DATABASE_URL", "sqlite:///agrohub.db")
backup_path = None

if raw_url.startswith("sqlite:///") and raw_url != "sqlite:///:memory:":
    db_name = raw_url[len("sqlite:///"):].split("?", 1)[0]
    db_path = Path(db_name)
    if not db_path.is_absolute():
        db_path = ROOT / "instance" / db_path
    if db_path.exists() and db_path.is_file():
        backup_dir = ROOT / "backups"
        backup_dir.mkdir(exist_ok=True)
        backup_path = backup_dir / f"agrohub_before_migration_{datetime.now():%Y%m%d_%H%M%S}.db"
        shutil.copy2(db_path, backup_path)

from app import app, db  # noqa: E402 - import after optional backup

with app.app_context():
    db.create_all()
    print("AgroHub database initialization completed. Existing tables and records were preserved.")
    if backup_path:
        print(f"Database backup: {backup_path}")
    else:
        print("No default SQLite database file was found to back up; verify DATABASE_URL before running.")
