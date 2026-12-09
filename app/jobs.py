import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from app.config import get_settings

_JOB_ID = re.compile(r"^[0-9a-f]{32}$")


def new_job_dir() -> tuple[str, Path]:
    job_id = uuid.uuid4().hex
    path = get_settings().output_dir / job_id
    path.mkdir(parents=True)
    return job_id, path


def valid_job_id(job_id: str) -> bool:
    return bool(_JOB_ID.match(job_id))


def job_dir(job_id: str) -> Path | None:
    """Resolve a job id from a URL. Only server-generated ids are accepted."""
    if not _JOB_ID.match(job_id):
        return None
    path = get_settings().output_dir / job_id
    return path if path.is_dir() else None


STATUS_FILE = "status.json"


def write_status(path: Path, status: dict) -> None:
    """Atomically replace the job's status.json (pending -> done | failed)."""
    tmp = path / (STATUS_FILE + ".tmp")
    tmp.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path / STATUS_FILE)


def read_status(path: Path) -> dict | None:
    try:
        return json.loads((path / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cleanup_old_jobs() -> int:
    settings = get_settings()
    if not settings.output_dir.is_dir():
        return 0
    cutoff = time.time() - settings.job_ttl_hours * 3600
    removed = 0
    for d in settings.output_dir.iterdir():
        if d.is_dir() and _JOB_ID.match(d.name) and d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)
            removed += 1
    return removed
