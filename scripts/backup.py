#!/usr/bin/env python3
"""
Database backup script for Cipher Labs Bot.

Usage:
    python scripts/backup.py

Requires pg_dump to be in PATH and DATABASE_URL environment variable.
"""

import subprocess
import sys
import os
from datetime import datetime
from pathlib import Path


def main():
    url = os.getenv("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL environment variable not set")
        sys.exit(1)

    # Check pg_dump is available
    try:
        subprocess.run(["pg_dump", "--version"], capture_output=True, check=True)
    except FileNotFoundError:
        print("ERROR: pg_dump not found in PATH. Install PostgreSQL client tools.")
        sys.exit(1)

    backup_dir = os.getenv("BACKUP_DIR", "./backups")
    retention_days = int(os.getenv("BACKUP_RETENTION_DAYS", "14"))

    # Create backup directory
    Path(backup_dir).mkdir(parents=True, exist_ok=True)

    # Generate filename
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"cipherlabs-backup-{timestamp}.dump"
    output_path = os.path.join(backup_dir, filename)

    # Run pg_dump
    print(f"Backing up database...")
    try:
        subprocess.run(
            [
                "pg_dump",
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "--file", output_path,
                url,
            ],
            check=True,
        )
    except subprocess.CalledProcessError as e:
        print(f"ERROR: pg_dump failed with exit code {e.returncode}")
        sys.exit(1)

    print(f"Backup saved: {output_path}")

    # Prune old backups
    prune_old_backups(backup_dir, retention_days)


def prune_old_backups(backup_dir, retention_days):
    import time

    cutoff = time.time() - (retention_days * 86400)
    pruned = 0

    for f in Path(backup_dir).glob("cipherlabs-backup-*.dump"):
        if f.stat().st_mtime < cutoff:
            f.unlink()
            pruned += 1

    if pruned:
        print(f"Pruned {pruned} old backup(s) (older than {retention_days} days)")


if __name__ == "__main__":
    main()
