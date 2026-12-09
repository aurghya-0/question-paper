import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.models import GenerateRequest, Paper

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["sample_paper_bn.json", "sample_paper_en.json"])
def test_fixtures_validate(name):
    Paper.model_validate(load(name))


def test_marks_must_add_up():
    data = load("sample_paper_bn.json")
    data["full_marks"] = 50
    with pytest.raises(ValidationError, match="add up to 40"):
        Paper.model_validate(data)


def test_attempt_counts_only_n_questions():
    paper = Paper.model_validate(load("sample_paper_bn.json"))
    group_b = paper.sections[1]
    assert len(group_b.questions) == 7
    assert group_b.counted_marks == 5


def test_mcq_needs_four_options():
    data = load("sample_paper_bn.json")
    data["sections"][0]["questions"][0]["options"] = ["a", "b"]
    with pytest.raises(ValidationError, match="exactly 4 options"):
        Paper.model_validate(data)


def test_or_question_same_marks():
    data = load("sample_paper_bn.json")
    data["sections"][3]["questions"][0]["or_question"]["marks"] = 3
    with pytest.raises(ValidationError, match="same marks"):
        Paper.model_validate(data)


def test_board_class_mismatch():
    data = load("sample_paper_bn.json")
    data["board"] = "WBCHSE"
    with pytest.raises(ValidationError, match="does not belong"):
        Paper.model_validate(data)


def test_request_subject_must_fit_class():
    GenerateRequest(class_level=10, subject="physical_science", topic="গ্যাস")
    with pytest.raises(ValidationError):
        GenerateRequest(class_level=12, subject="physical_science", topic="gas")


@pytest.mark.parametrize(
    ("path", "value", "match"),
    [
        (("text",), "...", "placeholder"),
        (("text",), "…", "placeholder"),
        (("options",), ["...", "খ", "গ", "ঘ"], "placeholder"),
        (("options",), ["ক", "ক", "গ", "ঘ"], "different"),
        (("answer",), "চারগুণ ", None),  # trailing space is fine
        (("answer",), "পাঁচগুণ", "copied exactly"),
    ],
)
def test_content_checks(path, value, match):
    data = load("sample_paper_bn.json")
    q = data["sections"][0]["questions"][0]
    if path == ("answer",) and match is None:
        q["answer"] = q["options"][2] + " "
        Paper.model_validate(data)
        return
    q[path[0]] = value
    with pytest.raises(ValidationError, match=match):
        Paper.model_validate(data)
