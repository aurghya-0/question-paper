import json
import shutil
from pathlib import Path

import pytest

from app.models import Paper
from app.render import RenderError, render_paper

FIXTURES = Path(__file__).parent / "fixtures"

pytestmark = pytest.mark.skipif(shutil.which("typst") is None, reason="typst CLI not installed")


def load(name: str) -> Paper:
    return Paper.model_validate(json.loads((FIXTURES / name).read_text(encoding="utf-8")))


@pytest.mark.parametrize("name", ["sample_paper_bn.json", "sample_paper_en.json"])
def test_fixture_compiles(name, tmp_path):
    pdfs = render_paper(load(name), tmp_path)
    for mode in ("paper", "key"):
        assert pdfs[mode].stat().st_size > 5_000
        assert pdfs[mode].read_bytes().startswith(b"%PDF")


def test_bad_math_falls_back_to_text(tmp_path):
    paper = load("sample_paper_bn.json")
    paper.sections[2].questions[2].math = "P V = (( broken"
    pdfs = render_paper(paper, tmp_path, modes=("paper",))
    assert pdfs["paper"].exists()
    written = json.loads((tmp_path / "paper.json").read_text(encoding="utf-8"))
    assert written["sections"][2]["questions"][2]["math"] is None


def test_typst_text_is_not_interpreted_as_markup(tmp_path):
    paper = load("sample_paper_en.json")
    paper.sections[0].questions[0].text = '#panic("injected") *not bold* $x$ ]'
    pdfs = render_paper(paper, tmp_path, modes=("paper",))
    assert pdfs["paper"].exists()


def test_missing_binary_raises(tmp_path):
    from app.config import Settings

    with pytest.raises(RenderError, match="not found"):
        render_paper(load("sample_paper_en.json"), tmp_path, settings=Settings(typst_bin="no-such-typst"))


@pytest.mark.parametrize(("font", "embedded", "absent"), [
    ("sans", b"NotoSansBengali", b"NotoSerifBengali"),
    ("serif", b"NotoSerifBengali", b"NotoSansBengali"),
])
def test_paper_font_choice_is_embedded(tmp_path, font, embedded, absent):
    paper = load("sample_paper_bn.json").model_copy(update={"font": font})
    pdf = render_paper(paper, tmp_path, modes=("paper",))["paper"].read_bytes()
    assert embedded in pdf and absent not in pdf


def test_default_font_follows_language(tmp_path):
    bn = render_paper(load("sample_paper_bn.json"), tmp_path / "bn", modes=("paper",))["paper"].read_bytes()
    assert b"NotoSansBengali" in bn
    en = render_paper(load("sample_paper_en.json"), tmp_path / "en", modes=("paper",))["paper"].read_bytes()
    assert b"LibertinusSerif" in en
