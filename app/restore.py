"""
CLI to restore a database backup created by app.scheduler._backup_database
(see docs/Backups.md) - replaces manually stopping the container, copying
a .bak file over the live database, and restarting. Run with the app
stopped: overwriting the live SQLite file out from under a running
connection isn't safe.

Usage: python -m app.restore [backup] [--yes]
"""
import argparse
import shutil
import sys
from pathlib import Path

from app import database


def list_backups() -> list[Path]:
    """Newest first, matching _backup_database's own timestamped naming."""
    return sorted(database.BACKUP_DIR.glob(f"{database.DB_FILENAME}.*.bak"), key=lambda p: p.name, reverse=True)


def restore_backup(backup_path: Path) -> Path:
    """Copies backup_path over the live database file, returning its path."""
    if not backup_path.exists():
        raise FileNotFoundError(f"No such backup: {backup_path}")
    db_path = database.DATA_DIR / database.DB_FILENAME
    shutil.copy2(backup_path, db_path)
    return db_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Restore a MediaWishList database backup.")
    parser.add_argument("backup", nargs="?", help="Backup filename under BACKUP_DIR, or a path to a .bak file.")
    parser.add_argument("--yes", "-y", action="store_true", help="Skip the confirmation prompt.")
    args = parser.parse_args(argv)

    if not args.backup:
        backups = list_backups()
        if not backups:
            print(f"No backups found in {database.BACKUP_DIR}")
        else:
            print(f"Available backups in {database.BACKUP_DIR} (newest first):")
            for backup in backups:
                print(f"  {backup.name}")
        return 0

    backup_path = Path(args.backup)
    if not backup_path.is_absolute() and not backup_path.exists():
        backup_path = database.BACKUP_DIR / backup_path.name

    if not args.yes:
        db_path = database.DATA_DIR / database.DB_FILENAME
        answer = input(f"Overwrite {db_path} with {backup_path.name}? [y/N] ")
        if answer.strip().lower() != "y":
            print("Aborted.")
            return 1

    try:
        db_path = restore_backup(backup_path)
    except FileNotFoundError as exc:
        print(str(exc))
        return 1

    print(f"Restored {backup_path.name} to {db_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
