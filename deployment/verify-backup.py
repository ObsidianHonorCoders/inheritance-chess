#!/usr/bin/env python3
"""Verify and restore-check the SQLite files in a deployment backup."""

import hashlib
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path


DATABASES = ("games.sqlite", "accounts.sqlite", "revocations.sqlite")


def verify_manifest(directory):
    manifest = directory / "manifest.sha256"
    if manifest.is_symlink() or not manifest.is_file():
        raise RuntimeError("backup checksum manifest is missing")

    entries = {}
    for line in manifest.read_text(encoding="ascii").splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) != 2 or len(parts[0]) != 64:
            raise RuntimeError("backup checksum manifest is malformed")
        digest, name = parts
        if name.startswith("*"):
            name = name[1:]
        if not name or name in entries:
            raise RuntimeError("backup checksum manifest is malformed")
        entries[name] = digest

    paths = list(directory.glob("*.sqlite*"))
    if any(path.is_symlink() or not path.is_file() for path in paths):
        raise RuntimeError("backup contains a non-regular database or sidecar file")
    files = {path.name for path in paths}
    if files != set(entries):
        raise RuntimeError("backup files do not match the checksum manifest")
    for name in sorted(files):
        digest = hashlib.sha256((directory / name).read_bytes()).hexdigest()
        if digest != entries[name]:
            raise RuntimeError(f"backup checksum mismatch: {name}")


def verify_database(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"missing, empty, or unsafe database file: {path.name}")

    with tempfile.TemporaryDirectory(prefix="ichess-backup-check-") as directory:
        source_path = Path(directory) / path.name
        for sidecar in path.parent.glob(path.name + "-*"):
            if sidecar.is_file() and not sidecar.is_symlink():
                shutil.copy2(sidecar, Path(directory) / sidecar.name)
        shutil.copy2(path, source_path)
        source_uri = source_path.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(source_uri, uri=True)) as source:
            result = source.execute("PRAGMA integrity_check").fetchone()
            if result != ("ok",):
                raise RuntimeError(f"integrity check failed for {path.name}")
            table_count = source.execute(
                "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchone()[0]
            if table_count == 0:
                raise RuntimeError(f"database has no application tables: {path.name}")

            restored_path = Path(directory) / ("restored-" + path.name)
            with closing(sqlite3.connect(restored_path)) as restored:
                source.backup(restored)
                restored_result = restored.execute("PRAGMA integrity_check").fetchone()
                if restored_result != ("ok",):
                    raise RuntimeError(f"restore check failed for {path.name}")


def main():
    if len(sys.argv) != 2:
        raise RuntimeError("Usage: verify-backup.py BACKUP_DIRECTORY")
    backup_directory = Path(sys.argv[1]).resolve(strict=True)
    if not backup_directory.is_dir():
        raise RuntimeError("backup path must be a directory")
    verify_manifest(backup_directory)
    for database in DATABASES:
        verify_database(backup_directory / database)
    print("All three SQLite backups passed integrity and restore checks.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, RuntimeError) as error:
        print(f"Backup verification failed: {error}", file=sys.stderr)
        sys.exit(1)
