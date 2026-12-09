"""WBCHSE semester papers (Classes 11-12)."""

import asyncio
import json
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import boards
from app.llm.base import Completion, QuestionGenerator
from app.models import GenerateRequest, Paper
from app.prompts import build_user_prompt

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("subject", "semester", "marks", "minutes"),
    [
        ("physics", 3, 35, 90),       # practical-based, MCQ semester
        ("physics", 4, 35, 120),      # practical-based, written semester
        ("history", 3, 40, 90),       # project-based
        ("bengali", 4, 40, 120),
    ],
)
def test_semester_sets_marks_and_time(subject, semester, marks, minutes):
    req = GenerateRequest(class_level=12, subject=subject, scope="syllabus", semester=semester,
                          full_marks=100, duration_minutes=30)  # form values are overridden
    assert (req.full_marks, req.duration_minutes) == (marks, minutes)


@pytest.mark.parametrize(("class_level", "subject", "semester"), [
    (11, "physics", 3), (12, "physics", 1), (10, "physical_science", 1), (12, "physics", 5),
])
def test_semester_must_match_class(class_level, subject, semester):
    with pytest.raises(ValidationError, match="not valid for class"):
        GenerateRequest(class_level=class_level, subject=subject, scope="syllabus", semester=semester)


def test_no_semester_keeps_custom_marks():
    req = GenerateRequest(class_level=12, subject="physics", topic="তড়িৎ", full_marks=25, duration_minutes=60)
    assert (req.semester, req.full_marks, req.duration_minutes) == (None, 25, 60)


@pytest.mark.parametrize("marks", [35, 40])
def test_mcq_semester_blueprint_is_all_mcq(marks):
    plan = boards.blueprint(12, marks, "bn", semester=3)
    assert len(plan) == 1 and plan[0].marks_each == 1 and plan[0].count == marks
    assert "mcq" in plan[0].kind


@pytest.mark.parametrize("marks", [35, 40])
def test_written_semester_blueprint_has_no_mcq(marks):
    plan = boards.blueprint(11, marks, "bn", semester=2)
    assert sum(s.total for s in plan) == marks
    assert all("mcq" not in s.kind for s in plan)
    assert plan[-1].marks_each == 5 and plan[-1].or_questions > 0


def test_written_fallback_always_adds_up():
    for marks in range(10, 101):
        assert sum(s.total for s in boards.blueprint(12, marks, "bn", semester=4)) == marks


def test_prompt_describes_the_semester():
    req = GenerateRequest(class_level=12, subject="chemistry", scope="syllabus", semester=3)
    prompt = build_user_prompt(req, "bn")
    assert "WBCHSE Semester 3" in prompt and "OMR" in prompt
    assert "full_marks: 35" in prompt and "duration_minutes: 90" in prompt
    assert "topic: তৃতীয় সেমিস্টারের সম্পূর্ণ পাঠ্যক্রম" in prompt
    assert '"attempt": null' in prompt and "1 × 35 = 35" in prompt

    written = build_user_prompt(GenerateRequest(class_level=11, subject="history", topic="রেনেসাঁস",
                                                semester=2), "bn")
    assert "no MCQs" in written and "5 mark(s) each" in written


def mcq_paper(n: int) -> dict:
    return {
        "general_instructions": ["OMR শিটে উত্তর দাও।"],
        "sections": [{
            "title": "বিভাগ - ক", "instructions": None, "attempt": None,
            "questions": [
                {"number": f"1.{i}", "text": f"প্রশ্ন নম্বর {i}", "math": None, "marks": 1, "type": "mcq",
                 "options": ["ক", "খ", "গ", "ঘ"], "answer": "ক", "or_question": None}
                for i in range(1, n + 1)
            ],
        }],
    }


class Canned(QuestionGenerator):
    name = "canned"

    def __init__(self, reply: dict):
        self.reply = json.dumps(reply, ensure_ascii=False)

    async def _complete(self, system, messages):
        return Completion(self.reply, self.reply)


def test_generated_semester_paper_carries_semester_in_header():
    req = GenerateRequest(class_level=12, subject="physics", scope="syllabus", semester=3)
    paper = asyncio.run(Canned(mcq_paper(35)).generate(req)).paper
    assert (paper.semester, paper.full_marks, paper.duration_minutes) == (3, 35, 90)
    assert paper.topic == "তৃতীয় সেমিস্টারের সম্পূর্ণ পাঠ্যক্রম"


def test_paper_rejects_semester_of_other_class():
    data = json.loads((FIXTURES / "sample_paper_en.json").read_text(encoding="utf-8"))  # Class 11
    data["semester"] = 3
    with pytest.raises(ValidationError, match="does not belong to class"):
        Paper.model_validate(data)


@pytest.mark.skipif(shutil.which("typst") is None, reason="typst CLI not installed")
def test_semester_paper_renders(tmp_path):
    from app.render import render_paper

    data = {"board": "WBCHSE", "class_level": 12, "subject": "পদার্থবিদ্যা", "language": "bn", "semester": 3,
            "topic": "তৃতীয় সেমিস্টারের সম্পূর্ণ পাঠ্যক্রম", "full_marks": 35, "duration_minutes": 90,
            **mcq_paper(35)}
    pdfs = render_paper(Paper.model_validate(data), tmp_path)
    assert all(p.read_bytes().startswith(b"%PDF") for p in pdfs.values())
