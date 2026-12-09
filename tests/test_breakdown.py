"""Teacher-edited marks breakdown (the form's breakdown editor)."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main
from app.llm.base import Completion, QuestionGenerator
from app.models import GenerateRequest
from app.prompts import build_user_prompt

CUSTOM = [
    {"kind": "mcq", "marks_each": 1, "count": 10},
    {"kind": "short", "marks_each": 2, "count": 5, "extra": 2},
    {"kind": "long", "marks_each": 5, "count": 4, "or_questions": 2},
]  # 10 + 10 + 20 = 40


def req(**kw):
    base = dict(class_level=10, subject="physical_science", topic="আলো", full_marks=40, blueprint=CUSTOM)
    return GenerateRequest(**{**base, **kw})


def test_custom_breakdown_is_accepted_and_used_in_prompt():
    prompt = build_user_prompt(req(), "bn")
    assert '1 × 10 = 10' in prompt and '"attempt": 5' in prompt and "5 × 4 = 20" in prompt
    assert prompt.count("- Section ") == 3


def test_breakdown_must_match_full_marks():
    with pytest.raises(ValidationError, match="adds up to 40 marks, but full marks is 50"):
        req(full_marks=50)


def test_breakdown_must_match_semester_marks():
    # Semester IV physics is 35 marks; a 40-mark breakdown is rejected, a 35-mark one accepted.
    with pytest.raises(ValidationError, match="full marks is 35"):
        req(class_level=12, subject="physics", semester=4)
    ok = req(class_level=12, subject="physics", semester=4,
             blueprint=[{"kind": "short", "marks_each": 2, "count": 5}, {"kind": "long", "marks_each": 5, "count": 5}])
    assert ok.full_marks == 35 and len(ok.blueprint) == 2


@pytest.mark.parametrize(("bad", "match"), [
    ([{"kind": "essay", "marks_each": 1, "count": 40}], "kind"),
    ([{"kind": "mcq", "marks_each": 0, "count": 40}], "marks_each"),
    ([{"kind": "long", "marks_each": 5, "count": 8, "or_questions": 9}], "or_questions"),
    ([{"kind": "mcq", "marks_each": 1, "count": 8}] * 6, "at most 5"),
])
def test_invalid_sections_rejected(bad, match):
    with pytest.raises(ValidationError, match=match):
        req(blueprint=bad)


def test_too_many_questions_rejected():
    many = [{"kind": "mcq", "marks_each": 1, "count": 50, "extra": 10},
            {"kind": "very_short", "marks_each": 1, "count": 50, "extra": 10}]
    with pytest.raises(ValidationError, match="most a paper can have is 80"):
        req(full_marks=100, blueprint=many)


def test_empty_breakdown_means_default():
    assert req(blueprint=[]).blueprint is None


class Canned(QuestionGenerator):
    name = "canned"

    def __init__(self, reply):
        self.reply = json.dumps(reply, ensure_ascii=False)
        self.calls = 0

    async def _complete(self, system, messages):
        self.calls += 1
        return Completion(self.reply, self.reply)


def q(n, marks, kind, **kw):
    return {"number": n, "text": "একটি প্রশ্ন", "math": None, "marks": marks, "type": kind,
            "options": ["ক", "খ", "গ", "ঘ"] if kind == "mcq" else None,
            "answer": "ক" if kind == "mcq" else "উত্তর", "or_question": None, **kw}


def test_fitting_uses_the_custom_breakdown():
    # Model writes 2-mark long questions and forgets "attempt": fitting repairs it to the teacher's breakdown.
    reply = {"general_instructions": [], "sections": [
        {"title": "ক", "instructions": None, "attempt": None, "questions": [q(f"1.{i}", 1, "mcq") for i in range(10)]},
        {"title": "খ", "instructions": None, "attempt": None, "questions": [q(f"2.{i}", 2, "short") for i in range(7)]},
        {"title": "গ", "instructions": None, "attempt": None, "questions": [q(str(i), 2, "long") for i in range(4)]},
    ]}
    gen = Canned(reply)
    paper = asyncio.run(gen.generate(req())).paper
    assert gen.calls == 1
    assert paper.sections[1].attempt == 5
    assert {x.marks for x in paper.sections[2].questions} == {5}


def test_default_blueprint_endpoint():
    c = TestClient(main.app)
    data = c.get("/api/blueprint", params={"class_level": 10, "full_marks": 40}).json()
    assert sum(s["marks_each"] * s["count"] for s in data["sections"]) == 40
    assert {k["key"] for k in data["kinds"]} == {"mcq", "very_short", "short", "long"}
    sem = c.get("/api/blueprint", params={"class_level": 12, "semester": 3, "subject": "physics"}).json()
    assert sem["full_marks"] == 35 and sem["sections"] == [
        {"kind": "mcq", "marks_each": 1, "count": 35, "extra": 0, "or_questions": 0}]
    assert c.get("/api/blueprint", params={"class_level": 11, "semester": 3}).status_code == 422
