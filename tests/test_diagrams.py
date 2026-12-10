"""Physics figures: exact geometry from a one-line spec (app/diagrams.py), drawn in the PDF and on the web."""

import json
import math
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import bank, diagrams
from app.models import GenerateRequest, Paper, QuestionBody
from app.prompts import build_user_prompt
from app.render import render_paper

ALL_KINDS = [
    "lens type=convex f=10 u=30 h=2", "lens type=convex f=10 u=5 h=2", "lens type=concave f=10 u=20 h=3",
    "lens type=convex f=10 u=10 h=2", "mirror type=concave f=10 u=30 h=2", "mirror type=concave f=10 u=6 h=2",
    "mirror type=convex f=10 u=20 h=2", "mirror type=concave f=10 u=10", "slab i=45 n=1.5",
    "prism A=60 i=45 n=1.5", "circuit E=6V r=1Ω parts=R1:4,(R2:6|R3:3+A),K",
    "graph x=t_(s) y=v_(m/s) points=0:0,2:10,4:10,6:0", "graph x=V y=P k=12 xmax=6",
    "lens type=convex f=10 u=30 h=2 show=setup", "slab i=30 show=setup", "prism show=setup",
]


@pytest.mark.parametrize("spec", ALL_KINDS)
def test_every_kind_draws_within_its_frame(spec):
    fig = diagrams.figure(spec)
    assert fig["w"] > 0 and fig["h"] > 0 and fig["items"]
    for it in fig["items"]:
        points = [it["c"]] if it["t"] == "c" else [it["p"]] if it["t"] == "x" else it["p"]
        for x, y in points:
            assert -0.01 <= x <= fig["w"] + 0.01 and -0.01 <= y <= fig["h"] + 0.01
    assert fig["h"] < 1.2 * fig["w"], "the figure should not be stretched tall"


@pytest.mark.parametrize("kind, curve, f, u, v, m", [
    ("lens", "convex", 10, 30, 15, -0.5),          # real, inverted, diminished
    ("lens", "convex", 10, 5, -10, 2.0),           # virtual, upright, magnified (magnifying glass)
    ("lens", "concave", 10, 20, -20 / 3, 1 / 3),   # always virtual and diminished
    ("mirror", "concave", 10, 30, -15, -0.5),      # real image in front of the mirror
    ("mirror", "concave", 10, 6, 15, 2.5),         # virtual image behind it
    ("mirror", "convex", 10, 20, 20 / 3, 1 / 3),
])
def test_image_follows_the_formulas(kind, curve, f, u, v, m):
    got_v, got_m = diagrams._image(kind, curve, f, u)
    assert got_v == pytest.approx(v) and got_m == pytest.approx(m)


def _rays(fig):
    return [it["p"] for it in fig["items"] if it["t"] == "l" and it["s"] == 0.7 and not it["d"]]


def _text(fig, s):
    return next(it["p"] for it in fig["items"] if it["t"] == "x" and it["s"] == s)


@pytest.mark.parametrize("spec", ["lens type=convex f=10 u=30 h=2", "mirror type=concave f=10 u=30 h=2"])
def test_rays_meet_at_the_real_image(spec):
    fig = diagrams.figure(spec)
    tip = _text(fig, "A′")
    rays = _rays(fig)
    assert len(rays) == 2
    for ray in rays:
        (x1, y1), (x2, y2) = ray[-2], ray[-1]
        cross = (x2 - x1) * (tip[1] - y1) - (y2 - y1) * (tip[0] - x1)   # the image tip lies on the last segment
        assert abs(cross) < 1e-2


def test_setup_figure_has_no_rays_and_the_key_gets_them():
    spec = "lens type=convex f=10 u=30 h=2 show=setup"
    assert _rays(diagrams.figure(spec)) == []
    assert len(_rays(diagrams.key_figure(spec))) == 2
    assert diagrams.key_figure("lens type=convex f=10 u=30 h=2") is None   # already full: nothing extra


def test_snell_law():
    d = (math.sin(math.radians(45)), -math.cos(math.radians(45)))       # 45° to the normal, going down
    out = diagrams._refract(d, (0.0, 1.0), 1 / 1.5)
    assert math.degrees(math.asin(out[0])) == pytest.approx(math.degrees(math.asin(math.sin(math.radians(45)) / 1.5)))
    assert diagrams._refract((math.sin(math.radians(60)), -math.cos(math.radians(60))), (0.0, 1.0), 1.5) is None


@pytest.mark.parametrize("spec, message", [
    ("hologram x=1", "unknown diagram kind"),
    ("lens f=10", "u= is required"),
    ("lens f=ten u=3", "not a number"),
    ("lens f=10 u=30 show=maybe", "show="),
    ("prism A=75 i=15 n=1.8", "second face"),
    ("circuit parts=R1:4,X", "unknown circuit element"),
    ("circuit parts=(R1|R2", "unbalanced"),
    ("graph x=t y=v points=1:2", "2-12 points"),
    ("graph x=t y=v points=0:0,1:-3", "first quadrant"),
    ("lens " + "x=1 " * 60, "1-200 characters"),
])
def test_bad_specs_explain_themselves(spec, message):
    with pytest.raises(diagrams.DiagramError, match=message):
        diagrams.figure(spec)


def test_circuit_labels_and_graph_numbers():
    fig = diagrams.figure("circuit E=6V parts=R1:4,(R2:6|L),A")
    labels = {it["s"] for it in fig["items"] if it["t"] == "x"}
    assert {"R₁ = 4 Ω", "R₂ = 6 Ω", "A", "6V"} <= labels
    fig = diagrams.figure("graph x=t y=v points=0:0,4:20")
    assert all(it["n"] == 1 for it in fig["items"] if it["t"] == "x" and it["s"].isdigit())


def test_question_with_a_bad_diagram_goes_to_repair():
    with pytest.raises(ValidationError, match="diagram"):
        QuestionBody(number="1", text="চিত্রটি দেখো", marks=2, type="short", diagram="lens f=10")
    q = QuestionBody(number="1", text="চিত্রটি দেখো", marks=2, type="short", diagram="  ")
    assert q.diagram is None


def test_prompt_offers_figures_only_for_physics():
    physics = GenerateRequest(class_level=10, subject="physical_science", topic="আলো", full_marks=40)
    history = GenerateRequest(class_level=10, subject="history", topic="সংস্কার", full_marks=40)
    assert "lens type=convex|concave" in build_user_prompt(physics, "bn")
    assert "lens type=convex|concave" not in build_user_prompt(history, "bn")


def test_bank_keeps_the_diagram_and_shows_the_figure():
    paper = Paper.model_validate(json.loads(
        (Path(__file__).parent / "fixtures" / "sample_paper_bn.json").read_text(encoding="utf-8"))).model_dump(mode="json")
    bank.add_paper("job1", None, "physical_science", paper)
    found = [q for q in bank.search(10, "physical_science", limit=100)[0] if q["diagram"]]
    assert len(found) == 1 and found[0]["figure"]["items"]


@pytest.mark.skipif(shutil.which("typst") is None, reason="typst CLI not installed")
def test_every_kind_renders_in_the_pdf(tmp_path):
    base = json.loads((Path(__file__).parent / "fixtures" / "sample_paper_bn.json").read_text(encoding="utf-8"))
    template = {**base["sections"][-1]["questions"][0], "or_question": None}
    qs = [{**template, "number": str(10 + i), "text": "চিত্রটি দেখো।", "diagram": s} for i, s in enumerate(ALL_KINDS)]
    base["sections"] = [{"title": "ক", "instructions": None, "attempt": None, "questions": qs}]
    base["full_marks"] = sum(q["marks"] for q in qs)
    for size in ("a4", "a5"):
        out = tmp_path / size
        pdfs = render_paper(Paper.model_validate({**base, "page_size": size}), out)
        assert pdfs["paper"].stat().st_size > 20_000 and pdfs["key"].stat().st_size > 5_000
        data = json.loads((out / "paper.json").read_text(encoding="utf-8"))
        assert all(q["figure"] for q in data["sections"][0]["questions"])
