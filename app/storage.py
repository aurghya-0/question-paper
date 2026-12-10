"""Long-term storage of generated papers in Cloudflare R2 (S3-compatible), so teachers can reopen them later.

Objects live under  papers/<user id or "anon">/<job id>/{paper.pdf, key.pdf, paper.json}  in a private bucket.
The app checks ownership, then redirects to a short-lived presigned URL; bucket URLs are never handed out raw.
Content-Type and an inline Content-Disposition (with a readable filename) are stored on upload, so the PDF opens
in the browser's viewer without relying on per-request response overrides.

If R2 isn't configured (R2_* settings empty), get_storage() returns None and papers live only in the local
output folder until JOB_TTL_HOURS.
"""

import logging
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.config import Settings, get_settings

log = logging.getLogger(__name__)

STORED_FILES = {
    "paper.pdf": "application/pdf",
    "key.pdf": "application/pdf",
    "paper.json": "application/json",
}


def object_key(owner: int | None, job_id: str, name: str) -> str:
    return f"papers/{owner if owner is not None else 'anon'}/{job_id}/{name}"


class Storage(Protocol):
    def upload(self, key: str, path: Path, content_type: str, filename: str) -> None: ...
    def url(self, key: str, expires: int) -> str: ...
    def read(self, key: str) -> bytes: ...
    def delete(self, keys: list[str]) -> None: ...
    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...
    def list_keys(self, prefix: str) -> list[str]: ...


class R2Storage:
    def __init__(self, s: Settings):
        import boto3
        from botocore.config import Config

        self.bucket = s.r2_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=s.r2_endpoint or f"https://{s.r2_account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=s.r2_access_key_id,
            aws_secret_access_key=s.r2_secret_access_key,
            region_name="auto",
            # Newer boto3 adds integrity checksums by default; only send them when an operation requires one.
            config=Config(
                signature_version="s3v4",
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )

    def upload(self, key: str, path: Path, content_type: str, filename: str) -> None:
        with path.open("rb") as f:
            self.client.put_object(
                Bucket=self.bucket, Key=key, Body=f, ContentType=content_type,
                ContentDisposition=f'inline; filename="{filename}"',
                CacheControl="private, max-age=3600",
            )

    def url(self, key: str, expires: int) -> str:
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires
        )

    def read(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, keys: list[str]) -> None:
        for key in keys:
            self.client.delete_object(Bucket=self.bucket, Key=key)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def list_keys(self, prefix: str) -> list[str]:
        keys, token = [], None
        while True:
            kwargs = {"Bucket": self.bucket, "Prefix": prefix, **({"ContinuationToken": token} if token else {})}
            page = self.client.list_objects_v2(**kwargs)
            keys += [o["Key"] for o in page.get("Contents", [])]
            if not page.get("IsTruncated"):
                return sorted(keys)
            token = page["NextContinuationToken"]


def r2_configured(s: Settings | None = None) -> bool:
    s = s or get_settings()
    return bool(s.r2_bucket and s.r2_access_key_id and s.r2_secret_access_key and (s.r2_account_id or s.r2_endpoint))


@lru_cache
def _r2() -> R2Storage:
    return R2Storage(get_settings())


def get_storage() -> Storage | None:
    return _r2() if r2_configured() else None


def upload_job(storage: Storage, owner: int | None, job_id: str, job_path: Path, title: str) -> list[str]:
    """Upload the job's files; returns the names stored. Raises if any upload fails."""
    stored = []
    for name, content_type in STORED_FILES.items():
        path = job_path / name
        if not path.is_file():
            continue
        filename = _safe_filename(f"{title}-{name}".replace(".pdf", "").replace(".json", "") + path.suffix)
        storage.upload(object_key(owner, job_id, name), path, content_type, filename)
        stored.append(name)
    return stored


def _safe_filename(name: str) -> str:
    """ASCII-only for the Content-Disposition header (Bengali titles become a short generic name)."""
    ascii_name = "".join(c if c.isascii() and (c.isalnum() or c in " ._-()") else "_" for c in name)
    ascii_name = "_".join(filter(None, ascii_name.split("_"))).strip(" ._") or "paper"
    return ascii_name[:100]
