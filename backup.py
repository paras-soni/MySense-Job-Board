"""Copy the SQLite database to backups/ (safe while the server runs). Keeps the last 14."""
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from setup_lan import BASE_DIR, read_env

KEEP = 14


def main():
    source = BASE_DIR / "db.sqlite3"
    if not source.exists():
        raise SystemExit(f"Database not found: {source}")
    folder = Path(read_env().get("BACKUP_DIR") or BASE_DIR / "backups")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"jobsheets-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    for old in sorted(folder.glob("jobsheets-*.sqlite3"))[:-KEEP]:
        old.unlink()
    print(f"Backup saved: {target}")


if __name__ == "__main__":
    main()
