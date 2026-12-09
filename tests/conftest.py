import pytest

from app import accounts, db
from app.config import get_settings


@pytest.fixture(autouse=True)
def fresh_database(tmp_path, monkeypatch):
    """Every test gets its own empty accounts database and fresh sign-in attempt counters, and never reaches a
    real service configured in the developer's .env (R2 here; Claude is replaced by fakes in each test)."""
    s = get_settings()
    monkeypatch.setattr(s, "database_path", tmp_path / "test.db")
    for name in ("r2_account_id", "r2_access_key_id", "r2_secret_access_key", "r2_bucket", "r2_endpoint"):
        monkeypatch.setattr(s, name, "")
    monkeypatch.setattr(s, "anthropic_api_key", "test-key-not-real")
    db.init_db()
    accounts.reset_limiters()
    yield
    accounts.reset_limiters()
