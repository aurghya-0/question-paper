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
    paper.sections[2].questions[2].math = "P V = frac(1, 2"   # unclosed call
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


# Page width × height in points: A4, ISO B5 and A5.
PAGE_SIZES = {"a4": (595.27, 841.88), "b5": (498.89, 708.66), "a5": (419.52, 595.27)}


@pytest.mark.parametrize("size", ["a4", "b5", "a5"])
@pytest.mark.parametrize("name", ["sample_paper_bn.json", "sample_paper_en.json"])
def test_page_sizes(name, size, tmp_path):
    import re
    paper = load(name).model_copy(update={"page_size": size})
    pdfs = render_paper(paper, tmp_path)
    for mode in ("paper", "key"):
        boxes = re.findall(rb"/MediaBox\[0 0 ([\d.]+) ([\d.]+)\]", pdfs[mode].read_bytes())
        assert boxes, "no page found"
        w, h = (float(x) for x in boxes[0])
        assert (round(w), round(h)) == tuple(round(x) for x in PAGE_SIZES[size])


def test_smaller_pages_use_smaller_text():
    """Every text size in the template goes through pt(), which scales A4 sizes down for B5 and A5."""
    import re
    template = (Path(__file__).parent.parent / "templates" / "paper.typ").read_text(encoding="utf-8")
    assert "#let k = (a4: 1.0, b5: 0.91, a5: 0.85).at(page-size)" in template
    assert "size: pt(11.5)" in template
    assert not re.search(r"text\(\d", template), "a text size not scaled by pt()"
