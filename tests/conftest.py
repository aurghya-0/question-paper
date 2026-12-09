import pytest

from app import accounts, db
from app.config import get_settings


@pytest.fixture(autouse=True)
def fresh_database(tmp_path, monkeypatch):
    """Every test gets its own empty accounts database and fresh sign-in attempt counters."""
    monkeypatch.setattr(get_settings(), "database_path", tmp_path / "test.db")
    db.init_db()
    accounts.reset_limiters()
    yield
    accounts.reset_limiters()
