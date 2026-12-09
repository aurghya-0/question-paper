import json
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import get_settings
from app.llm import factory
from app.llm.base import GenerationError, GenerationResult, Usage
from app.models import Paper
from app.ratelimit import RateLimiter

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "sample_paper_bn.json").read_text(encoding="utf-8"))

BODY = {"class_level": 10, "subject": "physical_science", "topic": "গ্যাসের আচরণ", "full_marks": 40}

needs_typst = pytest.mark.skipif(shutil.which("typst") is None, reason="typst CLI not installed")


class FakeGenerator:
    name = "fake"

    async def generate(self, req):
        return GenerationResult(Paper.model_validate(FIXTURE), Usage(1000, 0, 4000, 6000, 1))


class FailingGenerator:
    name = "fake"

    async def generate(self, req):
        raise GenerationError("nope")


def wait_for_job(client, job_id: str, timeout: float = 30) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/papers/{job_id}")
        assert r.status_code == 200, r.text
        if r.json()["status"] != "pending":
            return r.json()
        time.sleep(0.05)
    raise AssertionError("job did not finish")


@pytest.fixture
def client(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "output_dir", tmp_path)
    monkeypatch.setattr(s, "auth_required", False)
    with TestClient(main.app) as c:
        main.app.state.limiter = RateLimiter(0, 0, 0)
        yield c
    for attr in ("limiter",):
        if hasattr(main.app.state, attr):
            delattr(main.app.state, attr)


@needs_typst
def test_generate_poll_and_download(client, monkeypatch):
    monkeypatch.setattr(factory, "get_generator", lambda: FakeGenerator())
    r = client.post("/api/papers", json=BODY)
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["status"] == "pending" and job["status_url"] == f"/api/papers/{job['job_id']}"

    data = wait_for_job(client, job["job_id"])
    assert data["status"] == "done"
    # 1000 in × $2 + 4000 cache reads × $0.10 + 6000 out × $10, per million tokens
    assert data["cost"]["usd"] == pytest.approx(0.0624)
    assert data["paper"]["full_marks"] == 40
    for url in (data["paper_url"], data["key_url"]):
        pdf = client.get(url)
        assert pdf.status_code == 200
        assert pdf.content.startswith(b"%PDF")
        assert pdf.headers["content-disposition"].startswith("inline")   # opens in the browser's PDF viewer
    assert main.app.state.limiter.in_flight == 0


def test_generation_error_marks_job_failed(client, monkeypatch):
    monkeypatch.setattr(factory, "get_generator", lambda: FailingGenerator())
    r = client.post("/api/papers", json=BODY)
    assert r.status_code == 202
    data = wait_for_job(client, r.json()["job_id"])
    assert data == {**data, "status": "failed", "error": "nope"}


def test_job_interrupted_by_restart_reports_failed(client, monkeypatch):
    from app import jobs

    job_id, path = jobs.new_job_dir()
    jobs.write_status(path, {"status": "pending", "owner": None, "created": time.time()})
    data = client.get(f"/api/papers/{job_id}").json()
    assert data["status"] == "failed" and "আবার তৈরি" in data["error"]


def test_invalid_request_is_422(client):
    r = client.post("/api/papers", json={**BODY, "class_level": 12})  # no physical_science in class 12
    assert r.status_code == 422


def test_download_rejects_bad_ids(client):
    assert client.get("/api/papers/..%2F..%2Fapp/paper.pdf").status_code == 404
    assert client.get("/api/papers/" + "0" * 32 + "/paper.pdf").status_code == 404
    assert client.get("/api/papers/" + "0" * 32 + "/paper.typ").status_code == 404
    assert client.get("/api/papers/" + "0" * 32 + "/status.json").status_code == 404
    assert client.get("/api/papers/" + "0" * 32).status_code == 404


def test_meta_lists_bengali_subjects(client):
    classes = client.get("/api/meta").json()["classes"]
    c10 = next(c for c in classes if c["class_level"] == 10)
    assert c10["board"] == "WBBSE"
    phys = next(s for s in c10["subjects"] if s["key"] == "physical_science")
    assert phys["bn"] == "ভৌতবিজ্ঞান" and phys["default_language"] == "bn"


def test_home_page_and_assets_are_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "প্রশ্নপত্র তৈরি" in r.text
    for asset in ("/static/app.css", "/static/app.js"):
        assert client.get(asset).status_code == 200


def test_session_when_sign_in_is_off(client):
    assert client.get("/api/session").json() == {"auth_required": False, "signed_in": True, "user": None}


def test_meta_lists_semesters_for_classes_11_and_12(client):
    classes = {c["class_level"]: c for c in client.get("/api/meta").json()["classes"]}
    assert [s["semester"] for s in classes[11]["semesters"]] == [1, 2]
    assert [(s["semester"], s["kind"], s["minutes"]) for s in classes[12]["semesters"]] == [
        (3, "mcq", 90), (4, "written", 120)]
    assert classes[10]["semesters"] == []
    marks = {s["key"]: s["semester_marks"] for s in classes[12]["subjects"]}
    assert marks["physics"] == 35 and marks["history"] == 40
