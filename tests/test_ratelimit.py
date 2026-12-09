from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import get_settings
from app.llm import factory
from app.llm.base import GenerationResult, Usage
from app.models import Paper
from app.ratelimit import IST, RateLimiter


class Clock:
    def __init__(self, t: float):
        self.t = t

    def __call__(self) -> float:
        return self.t


NOON = datetime(2026, 12, 9, 12, 0, tzinfo=IST).timestamp()


def test_per_ip_hourly_limit_rolls():
    clock = Clock(NOON)
    rl = RateLimiter(per_ip_per_hour=2, per_day=0, max_concurrent=0, clock=clock)
    assert rl.acquire("a") is None
    clock.t += 600
    assert rl.acquire("a") is None
    clock.t += 60
    rej = rl.acquire("a")
    assert rej and "এক ঘণ্টায়" in rej.message
    assert rej.retry_after == 3600 - 660 + 1
    assert rl.acquire("b") is None              # other IPs unaffected
    clock.t = NOON + 3601                        # first hit has rolled out of the window
    assert rl.acquire("a") is None


def test_daily_cap_resets_at_ist_midnight():
    clock = Clock(datetime(2026, 12, 9, 23, 0, tzinfo=IST).timestamp())
    rl = RateLimiter(per_ip_per_hour=0, per_day=2, max_concurrent=0, clock=clock)
    assert rl.acquire("a") is None and rl.acquire("b") is None
    rej = rl.acquire("c")
    assert rej and "আজকের" in rej.message
    assert rej.retry_after == 3600 + 1
    clock.t += 3601
    assert rl.acquire("c") is None


def test_concurrency_limit_and_release():
    rl = RateLimiter(per_ip_per_hour=0, per_day=0, max_concurrent=1, clock=Clock(NOON))
    assert rl.acquire("a") is None
    assert rl.acquire("b") is not None
    rl.release()
    assert rl.acquire("b") is None


class FakeGenerator:
    name = "fake"

    async def generate(self, req):
        from tests.test_api import FIXTURE
        return GenerationResult(Paper.model_validate(FIXTURE), Usage(1000, 0, 4000, 6000, 1))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "output_dir", tmp_path)
    monkeypatch.setattr(get_settings(), "auth_required", False)
    monkeypatch.setattr(factory, "get_generator", lambda: FakeGenerator())
    with TestClient(main.app) as c:
        main.app.state.limiter = RateLimiter(per_ip_per_hour=1, per_day=0, max_concurrent=0)
        yield c
    del main.app.state.limiter


def test_api_returns_429_with_retry_after(client):
    from tests.test_api import wait_for_job

    body = {"class_level": 10, "subject": "physical_science", "topic": "গ্যাস", "full_marks": 40,
            "include_answer_key": False}
    r = client.post("/api/papers", json=body)
    assert r.status_code == 202
    r2 = client.post("/api/papers", json=body)
    assert r2.status_code == 429
    assert int(r2.headers["retry-after"]) > 0
    assert "এক ঘণ্টায়" in r2.json()["detail"]
    wait_for_job(client, r.json()["job_id"])
    assert main.app.state.limiter.in_flight == 0   # slot released when the job finished
