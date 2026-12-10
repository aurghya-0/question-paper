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
    # phase 2: mechanics
    "incline angle=30 m=5kg forces=W,N,f", "incline angle=40 forces=components,F motion=up",
    "pulley type=atwood m1=2kg m2=3kg forces=yes", "pulley type=table forces=yes friction=yes",
    "forces list=10N:0,20N:90,15N:225 axes=yes", "forces list=F:30,mg:270,N:90 body=dot",
    "spring type=horizontal stretch=yes", "spring type=vertical stretch=yes", "projectile u=20 angle=45",
    # phase 2: geometry
    "triangle sides=5,6,7 unit=cm altitude=A", "triangle right=3,4 unit=সেমি. median=B bisector=C",
    "circle feature=chord", "circle feature=angles", "circle feature=cyclic diagonals=yes", "circle feature=tangent",
    "circle feature=tangents", "circle feature=diameter", "solid type=cylinder r=7 h=10 unit=cm",
    "solid type=cone r=3 h=4 slant=yes", "solid type=sphere r=7", "solid type=hemisphere r=5",
    "solid type=cuboid l=10 b=6 h=4 unit=cm", "solid type=cube a=5",
    "coord points=A:2:3,B:-1:4,C:-3:-2 join=all values=yes numbers=yes",
]


@pytest.mark.parametrize("spec", ALL_KINDS)
def test_every_kind_draws_within_its_frame(spec):
    fig = diagrams.figure(spec)
    assert fig["w"] > 0 and fig["h"] > 0 and fig["items"]
    for it in fig["items"]:
        points = [it["c"]] if it["t"] == "c" else [it["p"]] if it["t"] == "x" else it["p"]
        for x, y in points:
            assert -0.01 <= x <= fig["w"] + 0.01 and -0.01 <= y <= fig["h"] + 0.01
    assert fig["cm"] * fig["h"] / fig["w"] <= diagrams.MAX_HEIGHT_CM + 0.01, "the figure prints too tall"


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
    ("triangle sides=1,2,10", "do not make a triangle"),
    ("triangle sides=3,4,5 altitude=Z", "names a vertex"),
    ("circle feature=star", "feature="),
    ("forces list=a", "label:angle"),
    ("coord points=A:30:1", "within"),
    ("coord points=A:1:1 join=AZ", "join="),
    ("incline forces=X", "forces="),
    ("projectile angle=89", "between"),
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
    qs = [{**template, "number": str(10 + i), "text": "চিত্রটি দেখো।", "diagram": s, "marks": 2}
          for i, s in enumerate(ALL_KINDS)]
    base["sections"] = [{"title": "ক", "instructions": None, "attempt": None, "questions": qs}]
    base["full_marks"] = sum(q["marks"] for q in qs)
    for size in ("a4", "a5"):
        out = tmp_path / size
        pdfs = render_paper(Paper.model_validate({**base, "page_size": size}), out)
        assert pdfs["paper"].stat().st_size > 20_000 and pdfs["key"].stat().st_size > 5_000
        data = json.loads((out / "paper.json").read_text(encoding="utf-8"))
        assert all(q["figure"] for q in data["sections"][0]["questions"])


def _lines(fig, stroke=None):
    return [it["p"] for it in fig["items"] if it["t"] == "l" and (stroke is None or it["s"] == stroke)]


def test_triangle_altitude_is_perpendicular_and_sides_match():
    fig = diagrams.figure("triangle sides=5,6,7 altitude=A lengths=yes unit=cm")
    A, B, C = (_text(fig, n) for n in "ABC")
    D = _text(fig, "D")
    # A text sits beside its vertex, so compare the altitude line itself: it starts at A and ends on BC at 90°.
    altitude = next(p for p in _lines(fig, 0.8) if len(p) == 2)
    (ax, ay), (dx, dy) = altitude
    bc = next(p for p in fig["items"] if p["t"] == "g")["p"]   # the triangle: A, B, C
    (bx, by), (cx, cy) = bc[1], bc[2]
    assert abs((ax - dx) * (cx - bx) + (ay - dy) * (cy - by)) < 1e-6
    sides = sorted(math.dist(bc[i], bc[(i + 1) % 3]) for i in range(3))
    assert sides[0] / sides[2] == pytest.approx(5 / 7, rel=1e-3) and sides[1] / sides[2] == pytest.approx(6 / 7, rel=1e-3)
    assert {"৫ cm", "5 cm"} & {it["s"] for it in fig["items"] if it["t"] == "x"}
    assert D and A and B and C


def test_tangents_meet_the_radii_at_right_angles():
    fig = diagrams.figure("circle feature=tangents")
    segs = [p for p in _lines(fig, 0.8) if len(p) == 2]
    # radii OA, OB and tangents PA, PB share the touching points
    by_end = {}
    for a, b in segs:
        by_end.setdefault(tuple(b), []).append(a)
        by_end.setdefault(tuple(a), []).append(b)
    right = 0
    for point, others in by_end.items():
        for i in range(len(others)):
            for j in range(i + 1, len(others)):
                u = (others[i][0] - point[0], others[i][1] - point[1])
                v = (others[j][0] - point[0], others[j][1] - point[1])
                if abs(u[0] * v[0] + u[1] * v[1]) < 1e-3 * math.hypot(*u) * math.hypot(*v):
                    right += 1
    assert right >= 2


def test_projectile_height_and_range():
    fig = diagrams.figure("projectile u=20 angle=45")
    path = max(_lines(fig, 1.0), key=len)
    xs, ys = [p[0] for p in path], [p[1] for p in path]
    rng, height = max(xs) - min(xs), max(ys) - min(ys)
    assert height / rng == pytest.approx(math.tan(math.radians(45)) / 4, rel=0.02)   # H/R = tanθ/4


def test_friction_opposes_the_motion():
    down = diagrams.figure("incline angle=30 forces=f motion=down")
    up = diagrams.figure("incline angle=30 forces=f motion=up")
    def friction_dx(fig):
        arrow = next(p for p in _lines(fig, 1.0) if len(p) == 2 and math.dist(*p) == pytest.approx(1.4, abs=0.01))
        return arrow[1][0] - arrow[0][0]
    assert friction_dx(down) > 0 > friction_dx(up)   # sliding down: friction points up the slope (to the right)


def test_tall_figures_are_printed_narrower():
    fig = diagrams.figure("pulley type=atwood")
    assert fig["cm"] * fig["h"] / fig["w"] == pytest.approx(diagrams.MAX_HEIGHT_CM, rel=0.01)


def test_each_subject_gets_its_own_figures():
    maths = diagrams.prompt_help("mathematics")
    physics = diagrams.prompt_help("physics")
    assert "triangle sides=" in maths and "lens type=" not in maths
    assert "incline angle=" in physics and "triangle sides=" not in physics
    assert diagrams.prompt_help("history") is None
    req = GenerateRequest(class_level=9, subject="mathematics", topic="ত্রিভুজ", full_marks=40)
    assert "circle feature=" in build_user_prompt(req, "bn")


def test_small_questions_get_a_smaller_figure_beside_the_text():
    big = diagrams.figure("circle feature=angles")["cm"]
    paper = {"sections": [{"questions": [
        {"type": "mcq", "marks": 1, "diagram": "circle feature=angles"},
        {"type": "short", "marks": 2, "diagram": "circle feature=angles"},
        {"type": "long", "marks": 5, "diagram": "circle feature=angles"},
        {"type": "long", "marks": 2, "diagram": "circle feature=angles", "parts": [{"text": "x", "marks": 1}] * 2},
        {"type": "mcq", "marks": 1, "diagram": "lens type=convex f=10 u=30 h=2 show=setup"},
    ]}]}
    qs = diagrams.attach_figures(paper)["sections"][0]["questions"]
    assert [q["figure"].get("side", 0) for q in qs] == [1, 1, 0, 0, 1]
    assert qs[0]["figure"]["cm"] == pytest.approx(big * diagrams.SMALL_SCALE, abs=0.01)
    assert qs[2]["figure"]["cm"] == big
    assert qs[4]["figure_key"].get("side", 0) == 0   # the answer key's full ray diagram stays full size


def test_prompt_invites_figures_in_every_section():
    assert "MCQs and very short questions too" in diagrams.prompt_help("mathematics")
