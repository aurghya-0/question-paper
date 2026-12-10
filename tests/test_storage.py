"""Long-term storage of papers in R2 and the teacher's history ("আমার প্রশ্নপত্র")."""

import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from botocore.stub import ANY, Stubber
from fastapi.testclient import TestClient

from app import auth, db, main, storage
from app.config import Settings, get_settings
from app.llm import factory
from app.ratelimit import RateLimiter
from tests.test_api import BODY, FakeGenerator, needs_typst, wait_for_job

pytestmark = needs_typst


class FakeStorage:
    def __init__(self, fail_uploads: bool = False):
        self.objects: dict[str, dict] = {}
        self.fail_uploads = fail_uploads

    def upload(self, key, path, content_type, filename):
        if self.fail_uploads:
            raise RuntimeError("R2 is down")
        self.objects[key] = {"body": Path(path).read_bytes(), "type": content_type, "filename": filename}

    def url(self, key, expires):
        return f"https://r2.test/{key}?expires={expires}"

    def read(self, key):
        return self.objects[key]["body"]

    def delete(self, keys):
        for k in keys:
            self.objects.pop(k, None)

    def put_bytes(self, key, data, content_type):
        self.objects[key] = {"body": data, "type": content_type, "filename": None}

    def list_keys(self, prefix):
        return sorted(k for k in self.objects if k.startswith(prefix))


@pytest.fixture
def fake():
    return FakeStorage()


@pytest.fixture
def client(tmp_path, monkeypatch, fake):
    s = get_settings()
    monkeypatch.setattr(s, "output_dir", tmp_path / "out")
    monkeypatch.setattr(s, "auth_required", False)
    monkeypatch.setattr(factory, "get_generator", lambda: FakeGenerator())
    monkeypatch.setattr(main, "get_storage", lambda: fake)
    with TestClient(main.app) as c:
        main.app.state.limiter = RateLimiter(0, 0, 0)
        yield c
    del main.app.state.limiter


def generate(client) -> str:
    job_id = client.post("/api/papers", json={**BODY, "semester": None}).json()["job_id"]
    assert wait_for_job(client, job_id)["status"] == "done"
    local = get_settings().output_dir / job_id
    for _ in range(250):   # upload, database row and (once stored) removal of the local copy follow the status
        row = db.get_paper(job_id)
        if row and (not row["stored"] or not local.exists()):
            break
        time.sleep(0.02)
    return job_id


def expire_local_copy(job_id):
    shutil.rmtree(get_settings().output_dir / job_id, ignore_errors=True)


def test_finished_paper_is_uploaded_and_logged(client, fake):
    job_id = generate(client)
    prefix = f"papers/anon/{job_id}/"
    assert set(fake.objects) == {prefix + "paper.pdf", prefix + "key.pdf", prefix + "paper.json"}
    pdf = fake.objects[prefix + "paper.pdf"]
    assert pdf["type"] == "application/pdf" and pdf["body"].startswith(b"%PDF")
    assert pdf["filename"].startswith("class10-physical_science-") and pdf["filename"].endswith("-paper.pdf")
    assert pdf["filename"].isascii()
    row = db.get_paper(job_id)
    assert row["stored"] == 1 and row["has_key"] == 1 and row["question_count"] == 22   # 5 + 7 + 5 + 5 in the sample paper
    assert row["topic"] == "গ্যাসের আচরণ" and row["scope"] == "topic"


def test_history_lists_papers_newest_first(client):
    first, second = generate(client), generate(client)
    data = client.get("/api/papers").json()
    assert data["storage"] is True and data["total"] == 2
    assert [p["job_id"] for p in data["papers"]] == [second, first]
    assert all(p["available"] for p in data["papers"])
    page = client.get("/api/papers", params={"limit": 1, "offset": 1}).json()
    assert [p["job_id"] for p in page["papers"]] == [first]


def test_uploaded_paper_leaves_nothing_on_the_server(client, fake):
    job_id = generate(client)
    assert not (get_settings().output_dir / job_id).exists()      # no local copy once it is in R2
    data = client.get(f"/api/papers/{job_id}").json()             # the poll that follows still finds it
    assert data["status"] == "done" and data["paper"]["full_marks"] == 40
    r = client.get(f"/api/papers/{job_id}/paper.pdf", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("https://r2.test/")


def test_paper_without_r2_opens_from_local_folder(client, monkeypatch):
    monkeypatch.setattr(main, "get_storage", lambda: None)
    job_id = generate(client)
    assert (get_settings().output_dir / job_id).exists()
    r = client.get(f"/api/papers/{job_id}/paper.pdf", follow_redirects=False)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert r.headers["content-disposition"].startswith("inline")


def test_old_paper_reopens_from_r2(client, fake):
    job_id = generate(client)
    expire_local_copy(job_id)

    data = client.get(f"/api/papers/{job_id}").json()
    assert data["status"] == "done" and data["paper"]["full_marks"] == 40
    assert data["key_url"] == f"/api/papers/{job_id}/key.pdf" and data["cost"]["usd"] == pytest.approx(0.0624)

    r = client.get(f"/api/papers/{job_id}/key.pdf", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == f"https://r2.test/papers/anon/{job_id}/key.pdf?expires=300"
    assert r.headers["cache-control"] == "no-store"


def test_delete_removes_files_and_history_but_keeps_cost(client, fake):
    job_id = generate(client)
    assert client.delete(f"/api/papers/{job_id}").json() == {"deleted": True}
    assert fake.objects == {}
    assert not (get_settings().output_dir / job_id).exists()
    assert client.get("/api/papers").json()["total"] == 0
    assert client.get(f"/api/papers/{job_id}").status_code == 404
    with db.connect() as c:   # the row stays (marked deleted) so the admin's cost totals stay right
        assert c.execute("SELECT deleted, cost_usd FROM papers WHERE job_id = ?", (job_id,)).fetchone()[0] == 1


def test_failed_upload_keeps_local_copy(client, monkeypatch):
    broken = FakeStorage(fail_uploads=True)
    monkeypatch.setattr(main, "get_storage", lambda: broken)
    job_id = generate(client)
    assert db.get_paper(job_id)["stored"] == 0
    assert client.get(f"/api/papers/{job_id}/paper.pdf").status_code == 200   # still served locally
    assert client.get("/api/papers").json()["papers"][0]["available"] is True
    expire_local_copy(job_id)
    assert client.get(f"/api/papers/{job_id}/paper.pdf").status_code == 404


def test_without_r2_papers_last_only_as_long_as_the_local_copy(client, monkeypatch):
    monkeypatch.setattr(main, "get_storage", lambda: None)
    job_id = generate(client)
    assert client.get("/api/papers").json()["storage"] is False
    expire_local_copy(job_id)
    assert client.get("/api/papers").json()["papers"][0]["available"] is False
    assert client.get(f"/api/papers/{job_id}").status_code == 404


def test_teachers_only_see_their_own_history(client, monkeypatch, fake):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    monkeypatch.setattr(get_settings(), "secret_key", "s" * 40)
    for mobile, name in (("9830000011", "A"), ("9830000012", "B")):
        db.create_user(mobile, name, auth.hash_password("password-123"), "teacher", must_change_password=False)

    client.post("/api/session", json={"mobile": "9830000011", "password": "password-123"})
    job_id = generate(client)
    assert f"papers/{db.get_user_by_mobile('9830000011').id}/{job_id}/paper.pdf" in fake.objects
    expire_local_copy(job_id)

    client.cookies.clear()
    client.post("/api/session", json={"mobile": "9830000012", "password": "password-123"})
    assert client.get("/api/papers").json()["total"] == 0
    for r in (client.get(f"/api/papers/{job_id}"),
              client.get(f"/api/papers/{job_id}/paper.pdf", follow_redirects=False),
              client.delete(f"/api/papers/{job_id}")):
        assert r.status_code == 404
    assert len(fake.objects) == 3   # nothing was deleted

    client.cookies.clear()
    assert client.get("/api/papers").status_code == 401


# ---------- the real boto3 client, offline ----------

R2 = Settings(_env_file=None, r2_account_id="acc123", r2_access_key_id="AKIDEXAMPLE", r2_secret_access_key="secret",
              r2_bucket="papers-bucket")


def test_r2_configured_flags():
    assert storage.r2_configured(R2)
    assert not storage.r2_configured(Settings(_env_file=None, r2_bucket="b"))   # ignore the developer's .env


def test_r2_presigned_url_points_at_the_account_endpoint():
    url = storage.R2Storage(R2).url("papers/7/abc/paper.pdf", 300)
    parts = urlparse(url)
    assert parts.netloc in ("acc123.r2.cloudflarestorage.com", "papers-bucket.acc123.r2.cloudflarestorage.com")
    assert parts.path.endswith("papers/7/abc/paper.pdf")
    query = parse_qs(parts.query)
    assert query["X-Amz-Expires"] == ["300"] and "X-Amz-Signature" in query
    assert "auto" in query["X-Amz-Credential"][0]


def test_r2_upload_sets_type_and_inline_filename(tmp_path):
    r2 = storage.R2Storage(R2)
    f = tmp_path / "paper.pdf"
    f.write_bytes(b"%PDF-1.7 test")
    with Stubber(r2.client) as stub:
        stub.add_response("put_object", {}, {
            "Bucket": "papers-bucket", "Key": "papers/7/abc/paper.pdf", "Body": ANY,
            "ContentType": "application/pdf", "ContentDisposition": 'inline; filename="class10-x-paper.pdf"',
            "CacheControl": "private, max-age=3600",
        })
        r2.upload("papers/7/abc/paper.pdf", f, "application/pdf", "class10-x-paper.pdf")
        stub.assert_no_pending_responses()


def test_tests_never_reach_real_r2():
    # conftest blanks the R2 settings, so a developer's real credentials in .env are never used by the suite.
    assert storage.get_storage() is None
