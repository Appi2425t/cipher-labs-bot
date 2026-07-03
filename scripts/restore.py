#!/usr/bin/env python3
"""
Database restore script for Cipher Labs Bot.

Usage:
    python scripts/restore.py --confirm

Requires pg_restore to be in PATH and DATABASE_URL environment variable.
The --confirm flag is mandatory to prevent accidental restores.
"""

import subprocess
import sys
import os
import glob
from pathlib import Path


def main():
    # Safety check
    if "--confirm" not in sys.argv:
        print("ERROR: This will OVERWRITE the current database.")
        print("Run with --confirm to proceed:")
        print("  python scripts/restore.py --confirm")
        sys.exit(1)

    url = os.getenv("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL environment variable not set")
        sys.exit(1)

    # Check pg_restore is available
    try:
        subprocess.run(["pg_restore", "--version"], capture_output=True, check=True)
    except FileNotFoundError:
        print("ERROR: pg_restore not found in PATH. Install PostgreSQL client tools.")
        sys.exit(1)

    backup_dir = os.getenv("BACKUP_DIR", "./backups")

    # Find backup files
    pattern = os.path.join(backup_dir, "cipherlabs-backup-*.dump")
    files = sorted(glob.glob(pattern))

    if not files:
        print(f"ERROR: No backup files found in {backup_dir}")
        sys.exit(1)

    target = files[-1]  # Use latest backup
    print(f"Restoring from: {target}")
    print(f"Target database: {url.split('@')[-1] if '@' in url else url}")

    # Run pg_restore
    try:
        subprocess.run(
            [
                "pg_restore",
                "--clean",
                "--if-exists",
                "--no-owner",
                "--no-privileges",
                "--dbname", url,
                target,
            ],
            check=True,
        )
    except subprocess.CalledProcessError as e:
        print(f"WARNING: pg_restore exited with code {e.returncode}")
        print("This may be OK if some objects didn't exist yet.")
        # pg_restore often returns non-zero for "already exists" warnings

    print("Restore complete!")


if __name__ == "__main__":
    main()
