"""Split questions: a question in marked parts, e.g. 5 = 2 + 3 or 1 + 2 + 2 (plan.md §12a)."""

import asyncio
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import bank, boards
from app.models import GenerateRequest, Paper, QuestionBody, SectionSpec
from app.prompts import build_user_prompt
from tests.test_blueprint import Canned, q

PARTS = [{"text": "সূত্রটি বিবৃত করো।", "marks": 2, "answer": "..ক"}, {"text": "একটি উদাহরণ দাও।", "marks": 3, "answer": ""}]


def test_parts_must_add_up_and_fit_the_type():
    ok = QuestionBody(number="4", text="নিচের প্রশ্নগুলির উত্তর দাও:", marks=5, type="long",
                      parts=[{"text": "সূত্রটি বিবৃত করো।", "marks": 2}, {"text": "একটি উদাহরণ দাও।", "marks": 3}])
    assert [p.marks for p in ok.parts] == [2, 3]
    with pytest.raises(ValidationError, match="must add up"):
        QuestionBody(number="4", text="প্রশ্ন", marks=5, type="long",
                     parts=[{"text": "প্রথম অংশ", "marks": 2}, {"text": "দ্বিতীয় অংশ", "marks": 2}])
    with pytest.raises(ValidationError, match="only short and long"):
        QuestionBody(number="1", text="প্রশ্ন", marks=2, type="very_short",
                     parts=[{"text": "প্রথম অংশ", "marks": 1}, {"text": "দ্বিতীয় অংশ", "marks": 1}])
    with pytest.raises(ValidationError, match="2-4 parts"):
        QuestionBody(number="4", text="প্রশ্ন", marks=5, type="long", parts=[{"text": "একটি অংশ মাত্র", "marks": 5}])
    with pytest.raises(ValidationError, match="placeholder"):
        QuestionBody(number="4", text="প্রশ্ন", marks=5, type="long",
                     parts=[{"text": "...", "marks": 2}, {"text": "দ্বিতীয় অংশ", "marks": 3}])


@pytest.mark.parametrize("spec, message", [
    ({"kind": "mcq", "marks_each": 1, "count": 5, "splits": [{"marks": [], "count": 1}]}, "Only short and long"),
    ({"kind": "long", "marks_each": 5, "count": 4, "splits": [{"marks": [2, 2], "count": 1}]}, "adding up to 5"),
    ({"kind": "long", "marks_each": 5, "count": 2, "splits": [{"marks": [2, 3], "count": 3}]}, "More split"),
    ({"kind": "long", "marks_each": 5, "count": 4, "splits": [{"marks": [5], "count": 1}]}, "2-4 parts"),
])
def test_split_specs_are_checked(spec, message):
    with pytest.raises(ValidationError, match=message):
        SectionSpec.model_validate(spec)


BLUEPRINT = [
    {"kind": "mcq", "marks_each": 1, "count": 10},
    {"kind": "short", "marks_each": 2, "count": 5},
    {"kind": "long", "marks_each": 5, "count": 4, "splits": [{"marks": [1, 2, 2], "count": 2}, {"marks": [], "count": 1}]},
]


def req():
    return GenerateRequest(class_level=10, subject="physical_science", topic="গ্যাস", full_marks=40, blueprint=BLUEPRINT)


def test_prompt_asks_for_the_splits():
    text = build_user_prompt(req(), "bn")
    assert "Split exactly 3 of these questions into marked parts: 2 into parts of 1+2+2 marks (in that order); " \
           "1 into 2-3 parts of your choosing." in text
    assert '"parts": [] (a whole question)' not in text   # that line is in the (static) system prompt, not here


def split(number, marks):
    return q(number, sum(marks), "long", parts=[{"text": f"অংশ {i} এর প্রশ্ন", "marks": m, "answer": "উত্তর"}
                                                 for i, m in enumerate(marks, start=1)], answer=None)


def paper(long_questions):
    return {"general_instructions": [], "sections": [
        {"title": "ক", "instructions": None, "attempt": None, "questions": [q(f"1.{i}", 1, "mcq") for i in range(1, 11)]},
        {"title": "খ", "instructions": None, "attempt": None, "questions": [q(f"2.{i}", 2) for i in range(1, 6)]},
        {"title": "গ", "instructions": None, "attempt": None, "questions": long_questions},
    ]}


GOOD = [split("3", [1, 2, 2]), split("4", [1, 2, 2]), split("5", [2, 3]), q("6", 5, "long")]


def test_split_paper_is_accepted():
    gen = Canned(paper(GOOD))
    result = asyncio.run(gen.generate(req())).paper
    assert gen.calls == 1
    assert [len(x.parts) for x in result.sections[2].questions] == [3, 3, 2, 0]


def test_wrong_splits_get_one_repair_then_are_kept():
    wrong = [split("3", [1, 2, 2]), split("4", [2, 3]), split("5", [2, 3]), q("6", 5, "long")]   # one 1+2+2 short
    gen = Canned(paper(wrong), paper(GOOD))
    asyncio.run(gen.generate(req()))
    assert gen.calls == 2
    gen = Canned(paper(wrong), paper(wrong))
    assert asyncio.run(gen.generate(req())).paper and gen.calls == 2   # still off after the repair: kept


def test_split_problems_explain_what_is_missing():
    plan = boards.plan_for(10, 40, "bn", None, req().blueprint)
    assert boards.split_problems(plan, paper(GOOD)["sections"]) == []
    problems = boards.split_problems(plan, paper([q(str(i), 5, "long") for i in range(3, 7)])["sections"])
    assert "needs 2 question(s) split 1+2+2, has 0" in problems[0] and "needs 3 split question(s) in all" in problems[1]


def test_bank_keeps_the_parts():
    data = json.loads((Path(__file__).parent / "fixtures" / "sample_paper_bn.json").read_text(encoding="utf-8"))
    bank.add_paper("job1", None, "physical_science", Paper.model_validate(data).model_dump(mode="json"))
    found = [x for x in bank.search(10, "physical_science", limit=100)[0] if x["parts"]]
    assert len(found) == 1 and [p["marks"] for p in found[0]["parts"]] == [3, 1]
    mcq = bank.search(10, "physical_science", group="mcq")[0][:1]
    built = Paper.model_validate(bank.build_paper(mcq + found, duration_minutes=30, exam_name=None,
                                                  school_name=None, font=None))
    assert built.sections[-1].questions[0].parts[0].marks == 3
