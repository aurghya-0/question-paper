"""The shared question bank: filing questions as papers finish, browsing, and building papers from it."""

import json

import pytest

from app import auth, bank, db
from app.config import get_settings
from app.models import Paper
from tests.test_api import FIXTURE, needs_typst
from tests.test_storage import client, fake, generate  # noqa: F401  (fixtures)


def sample() -> dict:
    return Paper.model_validate(FIXTURE).model_dump(mode="json")


def all_questions(paper: dict) -> list[dict]:
    out = []
    for s in paper["sections"]:
        for q in s["questions"]:
            out.append(q)
            if q.get("or_question"):
                out.append(q["or_question"])
    return out


def test_add_paper_files_every_question_once():
    paper = sample()
    n = len(all_questions(paper))
    assert bank.add_paper("job1", None, "physical_science", paper) == n
    assert bank.add_paper("job2", None, "physical_science", paper) == 0    # the same questions again: no duplicates
    _, total = bank.search(10, "physical_science")
    assert total == n
    assert bank.search(9, "physical_science")[1] == 0 and bank.search(10, "life_science")[1] == 0


def test_search_filters_and_facets():
    paper = sample()
    paper["sections"][0]["questions"][0]["chapter"] = "পরীক্ষার অধ্যায়"
    paper["sections"][0]["questions"][0]["difficulty"] = "hard"
    bank.add_paper("job1", None, "physical_science", paper)
    found, total = bank.search(10, "physical_science", chapter="পরীক্ষার অধ্যায়", difficulty="hard")
    assert total == 1 and found[0]["text"] == paper["sections"][0]["questions"][0]["text"]
    mcqs, _ = bank.search(10, "physical_science", group="mcq")
    assert mcqs and all(q["type"] == "mcq" and len(q["options"]) == 4 for q in mcqs)
    f = bank.facets(10, "physical_science")
    hard = sum(q.get("difficulty") == "hard" for q in all_questions(paper))
    assert f["total"] == len(all_questions(paper)) and f["difficulties"]["hard"] == hard
    assert {"chapter": "পরীক্ষার অধ্যায়", "count": 1} in f["chapters"]
    word = paper["sections"][0]["questions"][0]["text"].split()[0]
    assert bank.search(10, "physical_science", text=word)[1] >= 1


def test_teachers_never_see_who_wrote_a_question():
    bank.add_paper("job1", 7, "physical_science", sample())
    q = bank.search(10, "physical_science")[0][0]
    assert "user_id" not in q and "job_id" not in q and "fingerprint" not in q


def test_build_paper_lays_questions_out_by_type():
    bank.add_paper("job1", None, "physical_science", sample())
    qs, _ = bank.search(10, "physical_science", limit=100)
    chosen = [q for q in qs if q["group"] == "long"][:1] + [q for q in qs if q["group"] == "mcq"][:3]
    paper = Paper.model_validate(bank.build_paper(chosen, duration_minutes=30, exam_name="Test", school_name=None,
                                                  font="serif"))
    assert paper.full_marks == sum(q["marks"] for q in chosen)
    assert [s.questions[0].type for s in paper.sections] == ["mcq", "long"]   # MCQ first, whatever the pick order
    assert [q.number for q in paper.sections[0].questions] == ["1.1", "1.2", "1.3"]
    assert paper.sections[1].questions[0].number == "2"
    assert paper.board == "WBBSE" and paper.font == "serif" and paper.language == "bn"


@pytest.fixture
def signed_in(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "auth_required", True)
    monkeypatch.setattr(get_settings(), "secret_key", "s" * 40)
    for mobile, role in (("9830000031", "teacher"), ("9830000032", "teacher"), ("9830000033", "admin")):
        db.create_user(mobile, mobile, auth.hash_password("password-123"), role, must_change_password=False)

    def login(mobile):
        client.cookies.clear()
        assert client.post("/api/session", json={"mobile": mobile, "password": "password-123"}).status_code == 200
    return login


@needs_typst
def test_bank_is_shared_between_teachers(client, signed_in):  # noqa: F811
    signed_in("9830000031")
    generate(client)
    signed_in("9830000032")
    data = client.get("/api/bank", params={"class_level": 10, "subject": "physical_science"}).json()
    assert data["total"] == len(all_questions(sample())) and data["facets"]["total"] == data["total"]
    client.cookies.clear()
    assert client.get("/api/bank", params={"class_level": 10, "subject": "physical_science"}).status_code == 401


@needs_typst
def test_only_admins_remove_bank_questions(client, signed_in):  # noqa: F811
    bank.add_paper("job1", None, "physical_science", sample())
    qid = bank.search(10, "physical_science")[0][0]["id"]
    signed_in("9830000031")
    assert client.delete(f"/api/bank/{qid}").status_code == 403
    signed_in("9830000033")
    assert client.delete(f"/api/bank/{qid}").json() == {"deleted": True}
    assert client.delete(f"/api/bank/{qid}").status_code == 404
    assert all(q["id"] != qid for q in bank.search(10, "physical_science", limit=100)[0])


@needs_typst
def test_build_paper_from_bank_is_free_and_in_history(client, fake):  # noqa: F811
    bank.add_paper("job1", None, "physical_science", sample())
    qs, _ = bank.search(10, "physical_science", limit=100)
    ids = [q["id"] for q in qs if q["group"] in ("mcq", "short")][:8]
    marks = sum(q["marks"] for q in qs if q["id"] in ids)
    r = client.post("/api/bank/papers", json={"question_ids": ids, "duration_minutes": 45, "exam_name": "সাপ্তাহিক"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "done" and data["cost"]["usd"] == 0 and data["paper"]["full_marks"] == marks
    assert data["paper"]["exam_name"] == "সাপ্তাহিক"
    job_id = data["job_id"]
    assert f"papers/anon/{job_id}/paper.pdf" in fake.objects and fake.objects[f"papers/anon/{job_id}/paper.pdf"]["body"].startswith(b"%PDF")
    history = client.get("/api/papers").json()["papers"]
    assert history[0]["job_id"] == job_id
    assert client.get(f"/api/papers/{job_id}").json()["paper"]["full_marks"] == marks


@needs_typst
def test_build_paper_rejects_mixed_or_missing_questions(client):  # noqa: F811
    paper = sample()
    bank.add_paper("job1", None, "physical_science", paper)
    other = json.loads(json.dumps(paper)); other["class_level"] = 9
    bank.add_paper("job2", None, "physical_science", other)
    ten = bank.search(10, "physical_science")[0][0]["id"]
    nine = bank.search(9, "physical_science")[0][0]["id"]
    assert client.post("/api/bank/papers", json={"question_ids": [ten, nine]}).status_code == 422
    assert client.post("/api/bank/papers", json={"question_ids": [ten, 999999]}).status_code == 404
    one_mark = [q["id"] for q in bank.search(10, "physical_science", group="mcq")[0]][:1]
    assert client.post("/api/bank/papers", json={"question_ids": one_mark}).status_code == 422   # under 5 marks


def test_search_sorts_by_column():
    bank.add_paper("job1", None, "physical_science", sample())
    marks = [q["marks"] for q in bank.search(10, "physical_science", sort="marks", limit=100)[0]]
    assert marks == sorted(marks)
    marks = [q["marks"] for q in bank.search(10, "physical_science", sort="-marks", limit=100)[0]]
    assert marks == sorted(marks, reverse=True)
    order = {"easy": 0, "medium": 1, "hard": 2}
    levels = [order[q["difficulty"]] for q in bank.search(10, "physical_science", sort="difficulty", limit=100)[0]]
    assert levels == sorted(levels)
    unknown = bank.search(10, "physical_science", sort="nonsense; DROP TABLE x", limit=100)[1]   # falls back
    assert unknown == len(all_questions(sample()))
