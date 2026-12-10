"""Backups of the accounts database (SQLite) to Cloudflare R2, so a lost or replaced server loses nothing.

- snapshot(): a consistent copy via SQLite's online backup API (safe while the app runs), gzipped, uploaded as
  backups/app-<UTC timestamp>.db.gz. Only the newest BACKUP_KEEP are kept.
- The app marks the database "dirty" after account changes and new papers; a background loop backs up within
  BACKUP_INTERVAL_MINUTES of a change, and once at startup if the bucket has no backup yet.
- restore(): downloads a backup (default: the newest) to DATABASE_PATH. deploy.sh runs it automatically on a fresh
  server whose database is empty; `python -m app.manage restore-backup` does it by hand.

Backups contain password hashes (scrypt) and teachers' mobile numbers: keep the bucket private.
"""

import asyncio
import gzip
import logging
import sqlite3
import tempfile
import time
from pathlib import Path

from app.config import get_settings
from app.storage import Storage, get_storage

log = logging.getLogger(__name__)

PREFIX = "backups/"
_dirty = False


def mark_dirty() -> None:
    """Something in the database changed; the background loop will back it up soon."""
    global _dirty
    _dirty = True


def backup_keys(storage: Storage) -> list[str]:
    """Backup object keys, oldest first (the timestamp in the name sorts chronologically)."""
    return [k for k in storage.list_keys(PREFIX) if k.endswith(".db.gz")]


def snapshot(storage: Storage, keep: int | None = None) -> str:
    """Back up the database now; returns the new object key. Prunes all but the newest `keep` backups."""
    global _dirty
    s = get_settings()
    keep = keep or s.backup_keep
    _dirty = False   # cleared before copying: a change during the copy marks it dirty again
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "app.db"
        src = sqlite3.connect(s.database_path)
        dst = sqlite3.connect(copy)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        data = gzip.compress(copy.read_bytes(), compresslevel=6)
    key = f"{PREFIX}app-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}.db.gz"
    storage.put_bytes(key, data, "application/gzip")
    old = backup_keys(storage)[:-keep]
    if old:
        storage.delete(old)
    log.info("database backed up to R2 as %s (%d bytes, %d older removed)", key, len(data), len(old))
    return key


def restore(storage: Storage, key: str | None = None, path: Path | None = None) -> str:
    """Write a backup (the newest unless `key` is given) to the database path; returns the key restored."""
    keys = backup_keys(storage)
    if not keys:
        raise FileNotFoundError("no backups in the bucket")
    key = key or keys[-1]
    if key not in keys:
        raise FileNotFoundError(f"no backup named {key}")
    path = path or get_settings().database_path
    path.parent.mkdir(parents=True, exist_ok=True)
    data = gzip.decompress(storage.read(key))
    tmp = path.with_suffix(".restoring")
    tmp.write_bytes(data)
    check = sqlite3.connect(tmp)
    try:
        result = check.execute("PRAGMA integrity_check").fetchone()[0]   # fail before replacing anything
    finally:
        check.close()
    if result != "ok":
        tmp.unlink(missing_ok=True)
        raise ValueError(f"backup {key} failed the integrity check: {result}")
    for leftover in (path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        leftover.unlink(missing_ok=True)
    tmp.replace(path)
    log.info("database restored from %s", key)
    return key


async def backup_loop() -> None:
    """Runs for the app's lifetime: back up after changes, and once at startup if no backup exists."""
    s = get_settings()
    storage = get_storage()
    if storage is None:
        return
    try:
        if not await asyncio.to_thread(backup_keys, storage):
            await asyncio.to_thread(snapshot, storage)
    except Exception:
        log.exception("initial database backup failed")
    while True:
        await asyncio.sleep(s.backup_interval_minutes * 60)
        if not _dirty:
            continue
        try:
            await asyncio.to_thread(snapshot, storage)
        except Exception:
            log.exception("database backup failed; will retry")
            mark_dirty()
