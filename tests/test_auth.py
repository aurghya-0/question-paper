"""Accounts: mobile number + password, admin-created; sessions, password change, admin management."""

import time

import pytest
from fastapi.testclient import TestClient

from app import auth, db, main, manage
from app.config import Settings, get_settings
from app.llm import factory
from app.ratelimit import RateLimiter
from tests.test_api import BODY, FakeGenerator, needs_typst, wait_for_job

ADMIN = ("9830000001", "Head Master", "admin-pass-1")
RINA = ("9830000002", "রীনা দাস", "rina-pass-22")


# ---------- unit level ----------

@pytest.mark.parametrize(("raw", "expected"), [
    ("9830012345", "9830012345"), ("+91 98300 12345", "9830012345"), ("098300-12345", "9830012345"),
    ("919830012345", "9830012345"), ("1234567890", None), ("98300", None), ("", None), ("abc", None),
])
def test_normalize_mobile(raw, expected):
    assert auth.normalize_mobile(raw) == expected


def test_password_hashing():
    h = auth.hash_password("correct horse")
    assert h.startswith("scrypt$") and "correct horse" not in h
    assert auth.verify_password("correct horse", h)
    assert not auth.verify_password("wrong horse", h)
    assert not auth.verify_password("x", "not-a-hash")
    assert auth.hash_password("same") != auth.hash_password("same")   # random salt


def test_password_rules_and_temporary_passwords():
    assert auth.password_problem("short") and auth.password_problem("11111111")
    assert auth.password_problem("a good passphrase") is None
    temp = auth.temporary_password()
    assert len(temp) == 14 and temp.count("-") == 2 and not set(temp) & set("01ilo")


def make_user(mobile, name, password, role="teacher", must_change=False) -> db.User:
    return db.create_user(mobile, name, auth.hash_password(password), role, must_change_password=must_change)


def test_token_round_trip_tamper_expiry_and_revocation():
    s = Settings(secret_key="k" * 32, session_days=1)
    user = make_user(*RINA)
    token = auth.make_token(user, s)
    assert auth.read_token(token, s).id == user.id
    body, sig = token.rsplit(".", 1)
    assert auth.read_token(body + "." + "0" * len(sig), s) is None                    # forged signature
    assert auth.read_token(token, Settings(secret_key="x" * 32)) is None               # other server key
    assert auth.read_token(auth.make_token(user, Settings(secret_key="k" * 32, session_days=-1)), s) is None
    db.bump_session_version(user.id)
    assert auth.read_token(token, s) is None                                           # revoked
    fresh = auth.make_token(db.get_user(user.id), s)
    db.update_user(user.id, active=False)
    assert auth.read_token(fresh, s) is None                                           # deactivated


# ---------- API ----------

@pytest.fixture
def client(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "output_dir", tmp_path / "out")
    monkeypatch.setattr(s, "auth_required", True)
    monkeypatch.setattr(s, "secret_key", "test-secret-" * 4)
    monkeypatch.setattr(s, "login_attempts_per_15_min", 3)
    monkeypatch.setattr(factory, "get_generator", lambda: FakeGenerator())
    with TestClient(main.app) as c:
        main.app.state.limiter = RateLimiter(0, 0, 0)
        yield c
    if hasattr(main.app.state, "limiter"):
        del main.app.state.limiter


def sign_in(client, mobile, password):
    return client.post("/api/session", json={"mobile": mobile, "password": password})


@pytest.fixture
def admin(client):
    make_user(*ADMIN, role="admin")
    assert sign_in(client, "+91 98300 00001", ADMIN[2]).status_code == 200
    return client


def test_protected_until_signed_in(client):
    assert client.get("/api/session").json() == {"auth_required": True, "signed_in": False, "user": None}
    r = client.post("/api/papers", json=BODY)
    assert r.status_code == 401 and "প্রবেশ" in r.json()["detail"]
    for public in ("/", "/api/meta", "/healthz", "/api/blueprint?class_level=10"):
        assert client.get(public).status_code == 200


def test_sign_in_success_cookie_and_sign_out(client):
    make_user(*RINA)
    r = sign_in(client, "098300-00002", RINA[2])
    assert r.status_code == 200 and r.json()["user"]["name"] == "রীনা দাস"
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert client.get("/api/session").json()["user"]["mobile"] == RINA[0]
    assert db.get_user_by_mobile(RINA[0]).last_login is not None
    client.delete("/api/session")
    assert client.get("/api/session").json()["signed_in"] is False


@pytest.mark.parametrize(("mobile", "password"), [
    (RINA[0], "wrong-password"), ("9830099999", RINA[2]), ("not a number", RINA[2]),
])
def test_failed_sign_in_gives_one_message(client, mobile, password):
    make_user(*RINA)
    r = sign_in(client, mobile, password)
    assert r.status_code == 401 and "মোবাইল নম্বর বা পাসওয়ার্ড ঠিক নয়" in r.json()["detail"]


def test_deactivated_account_cannot_sign_in(client):
    user = make_user(*RINA)
    db.update_user(user.id, active=False)
    assert sign_in(client, RINA[0], RINA[2]).status_code == 401


def test_lockout_after_repeated_failures(client):
    make_user(*RINA)
    for _ in range(3):
        assert sign_in(client, RINA[0], "wrong-password").status_code == 401
    r = sign_in(client, RINA[0], RINA[2])   # even the right password is refused while locked out
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_temporary_password_must_be_changed_first(client):
    make_user(*RINA, must_change=True)
    r = sign_in(client, RINA[0], RINA[2])
    assert r.json()["user"]["must_change_password"] is True
    r = client.post("/api/papers", json=BODY)
    assert r.status_code == 403 and "নতুন পাসওয়ার্ড" in r.json()["detail"]

    bad = client.post("/api/account/password", json={"current_password": RINA[2], "new_password": "short"})
    assert bad.status_code == 400
    same = client.post("/api/account/password", json={"current_password": RINA[2], "new_password": RINA[2]})
    assert same.status_code == 400
    wrong = client.post("/api/account/password", json={"current_password": "nope", "new_password": "new-pass-123"})
    assert wrong.status_code == 400

    ok = client.post("/api/account/password", json={"current_password": RINA[2], "new_password": "new-pass-123"})
    assert ok.status_code == 200 and ok.json()["user"]["must_change_password"] is False
    assert client.post("/api/papers", json=BODY).status_code == 202   # this device stays signed in
    time.sleep(0.2)


def test_password_change_signs_out_other_devices(client):
    make_user(*RINA)
    other = TestClient(main.app)
    sign_in(other, RINA[0], RINA[2])
    sign_in(client, RINA[0], RINA[2])
    client.post("/api/account/password", json={"current_password": RINA[2], "new_password": "new-pass-123"})
    assert other.get("/api/session").json()["signed_in"] is False
    assert client.get("/api/session").json()["signed_in"] is True


def test_teacher_cannot_use_admin_api(client):
    make_user(*RINA)
    sign_in(client, RINA[0], RINA[2])
    assert client.get("/api/admin/users").status_code == 403
    assert client.post("/api/admin/users", json={"name": "X", "mobile": "9830000009"}).status_code == 403


def test_admin_creates_teacher_who_must_set_password(admin):
    r = admin.post("/api/admin/users", json={"name": "শ্যামল পাল", "mobile": "+91 98300 00003"})
    assert r.status_code == 201
    temp = r.json()["temporary_password"]
    assert r.json()["user"]["mobile"] == "9830000003"

    dup = admin.post("/api/admin/users", json={"name": "Again", "mobile": "9830000003"})
    assert dup.status_code == 409
    bad = admin.post("/api/admin/users", json={"name": "Bad", "mobile": "12345"})
    assert bad.status_code == 400

    teacher = TestClient(main.app)
    signed = sign_in(teacher, "9830000003", temp).json()["user"]
    assert signed["must_change_password"] is True


def test_admin_reset_password_revokes_sessions(admin):
    user = make_user(*RINA)
    teacher = TestClient(main.app)
    sign_in(teacher, RINA[0], RINA[2])
    r = admin.post(f"/api/admin/users/{user.id}/reset-password")
    temp = r.json()["temporary_password"]
    assert teacher.get("/api/session").json()["signed_in"] is False
    assert sign_in(teacher, RINA[0], RINA[2]).status_code == 401
    assert sign_in(teacher, RINA[0], temp).json()["user"]["must_change_password"] is True


def test_admin_deactivates_and_promotes(admin):
    user = make_user(*RINA)
    teacher = TestClient(main.app)
    sign_in(teacher, RINA[0], RINA[2])
    assert admin.patch(f"/api/admin/users/{user.id}", json={"active": False}).json()["user"]
    assert teacher.get("/api/session").json()["signed_in"] is False
    admin.patch(f"/api/admin/users/{user.id}", json={"active": True, "role": "admin", "name": " রীনা "})
    updated = db.get_user(user.id)
    assert updated.active and updated.role == "admin" and updated.name == "রীনা"


def test_last_active_admin_is_protected(admin):
    me = db.get_user_by_mobile(ADMIN[0])
    assert admin.patch(f"/api/admin/users/{me.id}", json={"role": "teacher"}).status_code == 409
    assert admin.patch(f"/api/admin/users/{me.id}", json={"active": False}).status_code == 409
    make_user("9830000004", "Second Admin", "second-pass-1", role="admin")
    assert admin.patch(f"/api/admin/users/{me.id}", json={"role": "teacher"}).status_code == 200


@needs_typst
def test_papers_are_private_and_logged(admin):
    make_user(*RINA)
    with TestClient(main.app) as teacher:   # "with" keeps the event loop (and the background job) alive
        sign_in(teacher, RINA[0], RINA[2])
        job_id = teacher.post("/api/papers", json=BODY).json()["job_id"]
        data = wait_for_job(teacher, job_id)
        assert teacher.get(data["paper_url"]).status_code == 200
    assert admin.get(f"/api/papers/{job_id}").status_code == 404     # even an admin can't open others' papers
    assert TestClient(main.app).get(data["paper_url"]).status_code == 401

    users = {u["mobile"]: u for u in admin.get("/api/admin/users").json()["users"]}
    assert users[RINA[0]]["papers"] == 1 and users[RINA[0]]["cost_usd"] == pytest.approx(0.0624)
    assert users[RINA[0]]["cost_inr"] > 0 and users[ADMIN[0]]["papers"] == 0


def test_rate_limit_is_per_account(client):
    main.app.state.limiter = RateLimiter(per_ip_per_hour=1, per_day=0, max_concurrent=0)
    make_user(*RINA)
    make_user("9830000005", "Other", "other-pass-1")
    sign_in(client, RINA[0], RINA[2])
    assert client.post("/api/papers", json=BODY).status_code == 202
    assert client.post("/api/papers", json=BODY).status_code == 429
    client.cookies.clear()
    sign_in(client, "9830000005", "other-pass-1")              # same IP, different account
    assert client.post("/api/papers", json=BODY).status_code == 202
    time.sleep(0.2)


def test_admin_api_hidden_when_sign_in_off(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", False)
    assert client.get("/api/admin/users").status_code == 404


# ---------- command line ----------

def test_manage_create_admin_and_reset(monkeypatch, capsys):
    monkeypatch.setenv("ADMIN_PASSWORD", "cli-admin-pass")
    manage.main(["create-admin", "--mobile", "+91 98300 00006", "--name", "CLI Admin"])
    user = db.get_user_by_mobile("9830000006")
    assert user.is_admin and not user.must_change_password
    assert auth.verify_password("cli-admin-pass", user.password_hash)

    with pytest.raises(SystemExit) as code:
        manage.main(["has-admin"])
    assert code.value.code == 0

    manage.main(["reset-password", "--mobile", "9830000006"])
    temp = capsys.readouterr().out.split(": ")[-1].split()[0]
    assert auth.verify_password(temp, db.get_user(user.id).password_hash)
    assert db.get_user(user.id).must_change_password


def test_manage_rejects_weak_password(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "short")
    with pytest.raises(SystemExit):
        manage.main(["create-admin", "--mobile", "9830000007"])
    assert db.get_user_by_mobile("9830000007") is None
