"""Approximate API cost of one paper, from the token usage Claude reports."""

from app.config import Settings
from app.llm.base import Usage


def estimate_cost(usage: Usage, s: Settings) -> dict:
    usd = (
        usage.input_tokens * s.price_input_per_mtok
        + usage.cache_write_tokens * s.price_cache_write_per_mtok
        + usage.cache_read_tokens * s.price_cache_read_per_mtok
        + usage.output_tokens * s.price_output_per_mtok
    ) / 1_000_000
    return {
        "usd": round(usd, 4),
        "inr": round(usd * s.usd_to_inr, 2),
        "input_tokens": usage.input_tokens + usage.cache_write_tokens + usage.cache_read_tokens,
        "output_tokens": usage.output_tokens,
        "api_calls": usage.calls,
    }
