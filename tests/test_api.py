import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import get_settings
from app.llm import factory
from app.llm.base import GenerationError
from app.llm.base import GenerationResult, Usage
from app.models import Paper

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "sample_paper_bn.json").read_text(encoding="utf-8"))

BODY = {"class_level": 10, "subject": "physical_science", "topic": "গ্যাসের আচরণ", "full_marks": 40}


class FakeGenerator:
    name = "fake"

    async def generate(self, req):
        return GenerationResult(Paper.model_validate(FIXTURE), Usage(1000, 0, 4000, 6000, 1))


class FailingGenerator:
    name = "fake"

    async def generate(self, req):
        raise GenerationError("nope")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "output_dir", tmp_path)
    with TestClient(main.app) as c:
        yield c


@pytest.mark.skipif(shutil.which("typst") is None, reason="typst CLI not installed")
def test_generate_and_download(client, monkeypatch):
    monkeypatch.setattr(factory, "get_generator", lambda: FakeGenerator())
    r = client.post("/api/papers", json=BODY)
    assert r.status_code == 200, r.text
    data = r.json()
    # 1000 in × $2 + 4000 cache reads × $0.10 + 6000 out × $10, per million tokens
    assert data["cost"]["usd"] == pytest.approx(0.0624)
    assert data["cost"]["api_calls"] == 1
    for url in (data["paper_url"], data["key_url"]):
        pdf = client.get(url)
        assert pdf.status_code == 200
        assert pdf.content.startswith(b"%PDF")
        assert "attachment" in pdf.headers["content-disposition"]


def test_generation_error_is_502(client, monkeypatch):
    monkeypatch.setattr(factory, "get_generator", lambda: FailingGenerator())
    r = client.post("/api/papers", json=BODY)
    assert r.status_code == 502
    assert r.json()["detail"] == "nope"


def test_invalid_request_is_422(client):
    r = client.post("/api/papers", json={**BODY, "class_level": 12})  # no physical_science in class 12
    assert r.status_code == 422


def test_download_rejects_bad_ids(client):
    assert client.get("/api/papers/..%2F..%2Fapp/paper.pdf").status_code == 404
    assert client.get("/api/papers/" + "0" * 32 + "/paper.pdf").status_code == 404
    assert client.get("/api/papers/" + "0" * 32 + "/paper.typ").status_code == 404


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
