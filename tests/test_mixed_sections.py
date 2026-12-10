"""Sections that combine question types of the same marks (e.g. 1-mark MCQs and very short answers)."""

import asyncio

import pytest
from pydantic import ValidationError

from app import boards
from app.models import GenerateRequest, SectionSpec
from app.prompts import build_user_prompt
from tests.test_blueprint import Canned, q

MIXED = {"kind": "mixed", "marks_each": 1, "count": 10,
         "parts": [{"kind": "mcq", "count": 6}, {"kind": "very_short", "count": 4}]}
REST = [{"kind": "short", "marks_each": 2, "count": 5}, {"kind": "long", "marks_each": 5, "count": 4}]


def req():
    return GenerateRequest(class_level=10, subject="physical_science", topic="গ্যাস", full_marks=40,
                           blueprint=[MIXED, *REST])


@pytest.mark.parametrize("bad, message", [
    ({**MIXED, "parts": [{"kind": "mcq", "count": 10}]}, "at least two"),
    ({**MIXED, "parts": [{"kind": "mcq", "count": 5}, {"kind": "mcq", "count": 5}]}, "only once"),
    ({**MIXED, "count": 9}, "sum of its parts"),
    ({**MIXED, "extra": 2}, "answer any"),
    ({"kind": "mcq", "marks_each": 1, "count": 4, "parts": [{"kind": "mcq", "count": 4}]}, "only for kind"),
])
def test_mixed_section_rules(bad, message):
    with pytest.raises(ValidationError, match=message):
        SectionSpec.model_validate(bad)


def test_prompt_asks_for_the_mix_in_order():
    text = build_user_prompt(req(), "bn")
    assert "Write exactly 10 questions in this order: 6 of multiple-choice" in text
    assert "then 4 of very short answer" in text
    assert "Counted marks: 1 × 10 = 10." in text


def paper(mcq: int, very_short: int, shuffled=False):
    first = [q(f"x{i}", 1, "mcq") for i in range(mcq)] + [q(f"y{i}", 1, "fill_blank") for i in range(very_short)]
    if shuffled:
        first = first[::-1]
    for i, item in enumerate(first, start=1):
        item["number"] = f"1.{i}"
    return {"general_instructions": [], "sections": [
        {"title": "ক", "instructions": None, "attempt": None, "questions": first},
        {"title": "খ", "instructions": None, "attempt": None, "questions": [q(f"2.{i}", 2) for i in range(1, 6)]},
        {"title": "গ", "instructions": None, "attempt": None,
         "questions": [q(str(i), 5, "long") for i in range(3, 7)]},
    ]}


def test_mixed_section_is_put_in_order_and_renumbered():
    gen = Canned(paper(6, 4, shuffled=True))
    result = asyncio.run(gen.generate(req())).paper
    qs = result.sections[0].questions
    assert gen.calls == 1
    assert [x.type for x in qs] == ["mcq"] * 6 + ["fill_blank"] * 4
    assert [x.number for x in qs] == [f"1.{i}" for i in range(1, 11)]


def test_wrong_mix_gets_one_repair_then_is_kept():
    gen = Canned(paper(7, 3), paper(6, 4))
    assert asyncio.run(gen.generate(req())).paper and gen.calls == 2   # repaired
    gen = Canned(paper(7, 3), paper(8, 2))
    result = asyncio.run(gen.generate(req())).paper                    # still off after the repair: kept
    assert gen.calls == 2 and result.full_marks == 40


def test_blueprint_endpoint_and_plan_carry_parts():
    plan = boards.plan_for(10, 40, "bn", None, req().blueprint)
    assert plan[0].kind_key == "mixed" and plan[0].parts == (("mcq", 6), ("very_short", 4))
    assert boards.mixed_part_problems(plan, paper(6, 4)["sections"]) == []
    assert boards.mixed_part_problems(plan, paper(5, 5)["sections"])
