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

    # Sign-in (app/auth.py). Empty ACCESS_CODES = sign-in off. SECRET_KEY signs session cookies; set a long
    # random value in production, or every restart signs everyone out.
    access_codes: str = ""
    secret_key: str = ""
    session_days: int = 30
    login_attempts_per_15_min: int = 10

    # Limits on paper generation (0 = no limit). Counted per teacher when sign-in is on, else per IP.
    # See app/ratelimit.py.
    rate_limit_per_ip_per_hour: int = 10
    daily_paper_limit: int = 300
    max_concurrent_generations: int = 4

    typst_bin: str = "typst"
    typst_timeout_seconds: int = 30
    output_dir: Path = ROOT_DIR / "output"
    job_ttl_hours: int = 24

    template_path: Path = ROOT_DIR / "templates" / "paper.typ"
    fonts_dir: Path = ROOT_DIR / "fonts"


@lru_cache
def get_settings() -> Settings:
    return Settings()
