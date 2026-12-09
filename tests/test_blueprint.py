import asyncio
import json

import pytest

from app import boards
from app.llm.base import Completion, GenerationError, QuestionGenerator
from app.models import GenerateRequest


@pytest.mark.parametrize("class_level", range(5, 13))
def test_blueprint_always_adds_up(class_level):
    for marks in range(10, 101):
        plan = boards.blueprint(class_level, marks, "bn")
        assert sum(s.total for s in plan) == marks
        assert all(s.count >= 1 for s in plan)


def test_prompt_contains_exact_counts():
    text = boards.pattern_guidance(boards.blueprint(10, 40, "bn"), 40)
    assert "Counted marks must total 40" in text
    assert '"attempt": 7' in text and "বিভাগ - ঘ" in text


def q(number, marks, type_="short", **extra):
    base = {"number": number, "text": "প্রশ্ন", "math": None, "marks": marks, "type": type_,
            "options": ["ক", "খ", "গ", "ঘ"] if type_ == "mcq" else None,
            "answer": "ক" if type_ == "mcq" else "উত্তর", "or_question": None}
    return {**base, **extra}


def paper_like_blueprint(long_marks=5, mcq_count=8, vs_attempt=None):
    """Class 10 / 40 marks paper with the blueprint's shape but sloppy arithmetic."""
    return {
        "general_instructions": [],
        "sections": [
            {"title": "ক", "instructions": None, "attempt": None,
             "questions": [q(f"1.{i}", 1, "mcq") for i in range(1, mcq_count + 1)]},
            {"title": "খ", "instructions": None, "attempt": vs_attempt,
             "questions": [q(f"2.{i}", 1, "very_short") for i in range(1, 10)]},
            {"title": "গ", "instructions": None, "attempt": None,
             "questions": [q(f"3.{i}", 2) for i in range(1, 6)]},
            {"title": "ঘ", "instructions": None, "attempt": None,
             "questions": [q(str(i), long_marks, "long", or_question=q(str(i), long_marks, "long"))
                           for i in range(4, 8)]},
        ],
    }


class Canned(QuestionGenerator):
    name = "canned"

    def __init__(self, *replies):
        self.replies = [json.dumps(r, ensure_ascii=False) for r in replies]
        self.calls = 0

    async def _complete(self, system, messages):
        self.calls += 1
        text = self.replies.pop(0)
        return Completion(text, text)


REQ = GenerateRequest(class_level=10, subject="physical_science", topic="গ্যাস", full_marks=40)


def test_sloppy_marks_are_fitted_without_a_repair_call():
    gen = Canned(paper_like_blueprint(long_marks=5, mcq_count=8, vs_attempt=None))
    paper = asyncio.run(gen.generate(REQ)).paper
    assert gen.calls == 1
    assert len(paper.sections[0].questions) == 7          # surplus MCQ dropped
    assert paper.sections[1].attempt == 7                  # answer any 7 of 9
    assert {x.marks for x in paper.sections[3].questions} == {4}
    assert paper.sections[3].questions[0].or_question.marks == 4


def test_too_few_questions_still_goes_to_repair():
    gen = Canned(paper_like_blueprint(mcq_count=5), paper_like_blueprint(mcq_count=4))
    with pytest.raises(GenerationError):
        asyncio.run(gen.generate(REQ))
    assert gen.calls == 2
