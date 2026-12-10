"""Inline math ($...$) in question text, options and answers: matrices and determinants print as real math."""

import json
import shutil
from pathlib import Path

import pytest

from app import mathtext, prompts
from app.models import Paper
from app.render import render_paper

FIXTURES = Path(__file__).parent / "fixtures"
needs_typst = pytest.mark.skipif(shutil.which("typst") is None, reason="typst CLI not installed")


@pytest.mark.parametrize(("expr", "tidied"), [
    ("mat(1, 2; 3, 4)", "mat(1, 2; 3, 4)"),
    ("mat(x+y, 2; 5, xy)", "mat(x+y, 2; 5, x y)"),                    # xy is not one variable
    ("mat(cosθ, sinθ; −sinθ, cosθ)", "mat(cos θ, sin θ; −sin θ, cos θ)"),
    ("a_ij = i^2 - j", "a_(i j) = i^2 - j"),
    ('mat(delim: "|", 2, 3; 4, 5)', 'mat(delim: "|", 2, 3; 4, 5)'),   # named argument and string kept
    ("adj(A)", '"adj"(A)'),
    ('x "সমান" 2', 'x "সমান" 2'),
    ("x সমান 2", 'x "সমান" 2'),
    ("arrow.r", "arrow.r"),
    ("sum_(i=1)^n i", "sum_(i=1)^n i"),
])
def test_tidy_fixes_what_typst_would_reject(expr, tidied):
    assert mathtext.tidy(expr) == tidied


def test_as_text_and_segments():
    assert mathtext.as_text("mat(1, 2; 3, 4)") == "(1, 2; 3, 4)"
    assert mathtext.as_text('mat(delim: "|", 2, 3; 4, 5)') == "|2, 3; 4, 5|"
    assert mathtext.segments("A = $mat(1, 2; 3, 4)$, B = $x$") == ["mat(1, 2; 3, 4)", "x"]
    assert mathtext.segments("costs $5") == []                     # unpaired: plain text


def test_prompt_asks_for_inline_matrices():
    assert "$mat(1, 2; 3, 4)$" in prompts.SYSTEM_PROMPT and "Never write a matrix as [1 2; 3 4]" in prompts.SYSTEM_PROMPT


def matrix_paper() -> Paper:
    data = json.loads((FIXTURES / "sample_paper_bn.json").read_text(encoding="utf-8"))
    q = data["sections"][0]["questions"][0]
    q.update(
        text="A = $mat(1, 2; 3, 4)$ এবং $mat(delim: \"|\", x, 2; 3, xy)$ = 0 হলে A² = ?",
        options=["$mat(7, 10; 15, 22)$", "$mat(1, 4; 9, 16)$", "$mat(2, 4; 6, 8)$", "$mat(7, 15; 10, 22)$"],
        answer="$mat(7, 10; 15, 22)$",
        diagram=None,
    )
    return Paper.model_validate(data)


@needs_typst
def test_matrices_compile_as_math(tmp_path):
    pdf = render_paper(matrix_paper(), tmp_path)
    assert pdf["paper"].stat().st_size > 5_000 and pdf["key"].exists()
    q = json.loads((tmp_path / "paper.json").read_text(encoding="utf-8"))["sections"][0]["questions"][0]
    assert "$mat(1, 2; 3, 4)$" in q["text"] and "x y" in q["text"]
    assert q["answer"] in q["options"]


@needs_typst
def test_one_bad_expression_costs_only_itself(tmp_path):
    paper = matrix_paper()
    q = paper.sections[0].questions[0]
    q.options = [q.options[0], "$mat(1, 4; 9, 16$", *q.options[2:]]   # unclosed: cannot compile
    render_paper(paper, tmp_path, modes=("paper",))
    written = json.loads((tmp_path / "paper.json").read_text(encoding="utf-8"))["sections"][0]["questions"][0]
    assert written["options"][1] == "mat(1, 4; 9, 16"                  # shown as plain text
    assert written["options"][0] == "$mat(7, 10; 15, 22)$"             # the rest stays math
    assert "$mat(1, 2; 3, 4)$" in written["text"]
    assert not list(tmp_path.glob("math-probe*"))


@needs_typst
def test_typst_code_inside_math_is_never_evaluated(tmp_path):
    paper = matrix_paper()
    paper.sections[0].questions[0].text = 'A = $#read("paper.json")$ হলে?'
    render_paper(paper, tmp_path, modes=("paper",))
    written = json.loads((tmp_path / "paper.json").read_text(encoding="utf-8"))["sections"][0]["questions"][0]
    assert "$" not in written["text"]
