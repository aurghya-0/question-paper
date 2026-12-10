from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", extra="ignore")

    anthropic_api_key: str | None = None
    claude_model: str = "claude-sonnet-5-5"
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    claude_max_tokens: int = 32000
    claude_refusal_fallback: bool = True

    # Prices for the cost estimate shown after each paper (US$ per million tokens; Claude Sonnet 5.5 list prices,
    # Dec 2026). Update them if the model or Anthropic's prices change. Cache writes are 1.25x input (5-min cache).
    price_input_per_mtok: float = 2.00
    price_output_per_mtok: float = 10.00
    price_cache_write_per_mtok: float = 2.50
    price_cache_read_per_mtok: float = 0.10
    usd_to_inr: float = 88.0  # rough exchange rate for the rupee figure

    # Accounts and sign-in (app/auth.py, app/db.py). Teachers log in with mobile number + password; admins
    # create accounts. SECRET_KEY signs session cookies: set a long random value in production, or every restart
    # signs everyone out. AUTH_REQUIRED=false turns sign-in off (local development only).
    auth_required: bool = True
    secret_key: str = ""
    session_days: int = 30
    login_attempts_per_15_min: int = 10
    database_path: Path = ROOT_DIR / "data" / "app.db"

    # Limits on paper generation (0 = no limit). Counted per teacher when sign-in is on, else per IP.
    # See app/ratelimit.py.
    rate_limit_per_ip_per_hour: int = 10
    daily_paper_limit: int = 300
    max_concurrent_generations: int = 4

    # Cloudflare R2 (S3-compatible) for keeping generated papers (app/storage.py). All empty = local files only,
    # kept for JOB_TTL_HOURS. R2_ENDPOINT overrides the default https://<account>.r2.cloudflarestorage.com
    # (e.g. for an EU-jurisdiction bucket: https://<account>.eu.r2.cloudflarestorage.com).
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = ""
    r2_endpoint: str = ""
    r2_url_seconds: int = 300   # lifetime of the presigned links teachers are redirected to
    # Database backups to R2 (app/backup.py): within this many minutes of a change; keep this many.
    backup_interval_minutes: int = 10
    backup_keep: int = 30

    typst_bin: str = "typst"
    typst_timeout_seconds: int = 30
    output_dir: Path = ROOT_DIR / "output"
    job_ttl_hours: int = 24

    template_path: Path = ROOT_DIR / "templates" / "paper.typ"
    fonts_dir: Path = ROOT_DIR / "fonts"


@lru_cache
def get_settings() -> Settings:
    return Settings()
