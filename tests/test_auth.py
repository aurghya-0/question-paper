import time

import pytest
from fastapi.testclient import TestClient

from app import auth, main
from app.config import Settings, get_settings
from app.llm import factory
from app.ratelimit import RateLimiter
from tests.test_api import BODY, FakeGenerator, needs_typst, wait_for_job

CODES = "রীনা দাস=rina-2026;Headmaster=head-7788"


def test_parse_codes():
    assert auth.parse_codes(CODES) == {"rina-2026": "রীনা দাস", "head-7788": "Headmaster"}
    assert auth.parse_codes("") == {}
    with pytest.raises(ValueError):
        auth.parse_codes("Short=abc")
    with pytest.raises(ValueError):
        auth.parse_codes("no-equals-sign")


def test_token_round_trip_tamper_expiry_and_revocation():
    s = Settings(access_codes=CODES, secret_key="k" * 32, session_days=1)
    token = auth.make_token("রীনা দাস", s)
    assert auth.read_token(token, s) == "রীনা দাস"
    body, sig = token.rsplit(".", 1)
    assert auth.read_token(body + "." + "0" * len(sig), s) is None              # bad signature
    assert auth.read_token(token, Settings(access_codes=CODES, secret_key="x" * 32)) is None  # other key
    assert auth.read_token(token, Settings(access_codes="Headmaster=head-7788", secret_key="k" * 32)) is None
    expired = Settings(access_codes=CODES, secret_key="k" * 32, session_days=-1)
    assert auth.read_token(auth.make_token("রীনা দাস", expired), s) is None


@pytest.fixture
def client(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "output_dir", tmp_path)
    monkeypatch.setattr(s, "access_codes", CODES)
    monkeypatch.setattr(s, "secret_key", "test-secret-" * 4)
    monkeypatch.setattr(s, "login_attempts_per_15_min", 3)
    monkeypatch.setattr(factory, "get_generator", lambda: FakeGenerator())
    with TestClient(main.app) as c:
        main.app.state.limiter = RateLimiter(0, 0, 0)
        yield c
    for attr in ("limiter", "login_limiter"):
        if hasattr(main.app.state, attr):
            delattr(main.app.state, attr)


def sign_in(client, code):
    return client.post("/api/session", json={"code": code})


def test_protected_until_signed_in(client):
    assert client.get("/api/session").json() == {"auth_required": True, "signed_in": False, "name": None}
    r = client.post("/api/papers", json=BODY)
    assert r.status_code == 401 and "প্রবেশ" in r.json()["detail"]
    assert client.get("/api/meta").status_code == 200   # form data stays public
    assert client.get("/").status_code == 200


def test_wrong_code_then_lockout(client):
    for _ in range(3):
        r = sign_in(client, "wrong-code")
        assert r.status_code == 401 and "ঠিক নয়" in r.json()["detail"]
    r = sign_in(client, "rina-2026")   # even the right code is refused while locked out
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_sign_in_sets_httponly_cookie_and_sign_out(client):
    r = sign_in(client, "  rina-2026 ")
    assert r.status_code == 200 and r.json()["name"] == "রীনা দাস"
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert client.get("/api/session").json()["signed_in"] is True
    client.delete("/api/session")
    assert client.get("/api/session").json()["signed_in"] is False


@needs_typst
def test_teachers_only_see_their_own_papers(client):
    sign_in(client, "rina-2026")
    job_id = client.post("/api/papers", json=BODY).json()["job_id"]
    data = wait_for_job(client, job_id)
    assert client.get(data["paper_url"]).status_code == 200

    client.cookies.clear()
    sign_in(client, "head-7788")
    assert client.get(f"/api/papers/{job_id}").status_code == 404
    assert client.get(data["paper_url"]).status_code == 404

    client.cookies.clear()
    assert client.get(data["paper_url"]).status_code == 401


def test_rate_limit_is_per_teacher(client):
    main.app.state.limiter = RateLimiter(per_ip_per_hour=1, per_day=0, max_concurrent=0)
    sign_in(client, "rina-2026")
    assert client.post("/api/papers", json=BODY).status_code == 202
    assert client.post("/api/papers", json=BODY).status_code == 429
    client.cookies.clear()
    sign_in(client, "head-7788")                # same IP, different teacher
    assert client.post("/api/papers", json=BODY).status_code == 202
    time.sleep(0.2)                              # let background jobs finish before teardown
