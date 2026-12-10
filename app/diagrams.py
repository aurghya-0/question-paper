"""Physics figures for questions, drawn exactly from a one-line spec the model writes (it never draws).

A question's `diagram` is e.g. "lens type=convex f=10 u=30 h=2 show=setup". `figure(spec)` checks it and returns
simple shapes in a y-down frame of `w` × `h` units, plus the printed width in cm:

    {"w": 12, "h": 6, "cm": 9, "items": [
        {"t": "l", "p": [[x, y], ...], "d": 0|1, "s": 0.8},   polyline (d = dashed, s = stroke in pt)
        {"t": "g", "p": [[x, y], ...], "f": 0|1},             closed polygon (f = filled)
        {"t": "c", "c": [x, y], "r": r, "f": 0|1},            circle
        {"t": "x", "p": [x, y], "s": "F₁", "a": "n", "n": 0|1}, text (a = side of the point: c n s e w ne nw se sw;
    ]}                                                          n = a number to print in the paper's digits)

templates/paper.typ and static/app.js draw these, so the PDF and the web page show the same figure. Ray diagrams
follow the thin lens / mirror formulas; refraction uses Snell's law; nothing is drawn by the model.
`key_figure(spec)` is the full version for the answer key when the question shows only the set-up.
"""

import math
import re

MAX_HEIGHT_CM = 7.0   # no figure prints taller than this on A4 (smaller pages scale it down further)
KINDS = ("lens", "mirror", "slab", "prism", "circuit", "graph",                # optics, electricity, graphs
         "incline", "pulley", "forces", "spring", "projectile",              # mechanics
         "triangle", "circle", "solid", "coord")                             # geometry (mathematics)
MAX_SPEC = 200


class DiagramError(ValueError):
    pass


# ---------- spec parsing ----------

def parse(spec: str) -> tuple[str, dict[str, str]]:
    spec = (spec or "").strip()
    if not spec or len(spec) > MAX_SPEC:
        raise DiagramError(f"diagram spec must be 1-{MAX_SPEC} characters")
    kind, *tokens = spec.split()
    kind = kind.lower()
    if kind not in KINDS:
        raise DiagramError(f"unknown diagram kind {kind!r}; use one of {', '.join(KINDS)}")
    params: dict[str, str] = {}
    for tok in tokens:
        if "=" not in tok:
            raise DiagramError(f"expected key=value, got {tok!r}")
        key, value = tok.split("=", 1)
        params[key.strip()] = value.strip()
    return kind, params


def _num(params: dict, key: str, default=None, lo=None, hi=None) -> float:
    raw = params.get(key)
    if raw is None:
        if default is None:
            raise DiagramError(f"{key}= is required")
        return float(default)
    try:
        value = float(raw.rstrip("°"))
    except ValueError:
        raise DiagramError(f"{key}={raw!r} is not a number") from None
    if (lo is not None and value < lo) or (hi is not None and value > hi):
        raise DiagramError(f"{key}={raw} must be between {lo} and {hi}")
    return value


def _choice(params: dict, key: str, options: tuple[str, ...]) -> str:
    value = params.get(key, options[0]).lower()
    if value not in options:
        raise DiagramError(f"{key}= must be one of {', '.join(options)}")
    return value


def _label(text: str) -> str:
    return text.replace("_", " ")


# ---------- drawing helpers (work in y-up "world" units; Canvas flips to y-down at the end) ----------

class Canvas:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def line(self, *pts, dashed=False, stroke=0.8):
        self.items.append({"t": "l", "p": [list(p) for p in pts], "d": int(dashed), "s": stroke})

    def poly(self, *pts, fill=True):
        self.items.append({"t": "g", "p": [list(p) for p in pts], "f": int(fill)})

    def circle(self, c, r, fill=False):
        self.items.append({"t": "c", "c": list(c), "r": r, "f": int(fill)})

    def text(self, p, s, anchor="c", number=False):
        self.items.append({"t": "x", "p": list(p), "s": s, "a": anchor, "n": int(number)})

    def arrowhead(self, tip, direction, size=0.28):
        dx, dy = direction
        n = math.hypot(dx, dy) or 1
        ux, uy = dx / n, dy / n
        bx, by = tip[0] - ux * size, tip[1] - uy * size
        px, py = -uy * size * 0.45, ux * size * 0.45
        self.poly(tip, (bx + px, by + py), (bx - px, by - py))

    def ray(self, *pts, dashed=False, arrows=True):
        """A light ray through pts with an arrowhead midway along each solid segment."""
        self.line(*pts, dashed=dashed, stroke=0.7)
        if arrows and not dashed:
            for a, b in zip(pts, pts[1:]):
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                if math.hypot(b[0] - a[0], b[1] - a[1]) > 0.8:
                    self.arrowhead(mid, (b[0] - a[0], b[1] - a[1]), size=0.24)

    def arrow(self, a, b, dashed=False):
        self.line(a, b, dashed=dashed, stroke=1.0)
        self.arrowhead(b, (b[0] - a[0], b[1] - a[1]))

    def finish(self, cm: float, pad: float = 0.6) -> dict:
        xs, ys = [], []
        for it in self.items:
            pts = it.get("p") if it["t"] != "c" else None
            if it["t"] == "c":
                (x, y), r = it["c"], it["r"]
                xs += [x - r, x + r]
                ys += [y - r, y + r]
            elif it["t"] == "x":
                xs.append(it["p"][0])
                ys.append(it["p"][1])
            else:
                xs += [p[0] for p in pts]
                ys += [p[1] for p in pts]
        x0, x1 = min(xs) - pad, max(xs) + pad
        y0, y1 = min(ys) - pad, max(ys) + pad
        flip = lambda p: [round(p[0] - x0, 3), round(y1 - p[1], 3)]   # noqa: E731
        out = []
        for it in self.items:
            it = dict(it)
            if it["t"] == "c":
                it["c"] = flip(it["c"])
                it["r"] = round(it["r"], 3)
            elif it["t"] == "x":
                it["p"] = flip(it["p"])
            else:
                it["p"] = [flip(p) for p in it["p"]]
            out.append(it)
        w, h = x1 - x0, y1 - y0
        cm = min(cm, MAX_HEIGHT_CM * w / h)   # tall figures (pulleys, vertical springs) get narrower, not taller
        return {"w": round(w, 3), "h": round(h, 3), "cm": round(cm, 2), "items": out}


def _tick(c: Canvas, x: float, label: str, below: bool = True):
    c.line((x, -0.12), (x, 0.12), stroke=0.6)
    c.text((x, -0.18 if below else 0.18), label, "s" if below else "n")


# ---------- lens and mirror (ray diagrams) ----------

WIDTH = 12.0   # drawing units across a ray diagram; heights are scaled to fit (rays stay straight)


def _image(kind: str, curve: str, f: float, u: float):
    """Image distance and magnification by the sign convention (object on the left at -u)."""
    if kind == "lens":
        fc = f if curve == "convex" else -f
        inv = 1 / fc - 1 / u          # 1/v - 1/u = 1/f with u -> -u
        v = math.inf if abs(inv) < 1e-9 else 1 / inv
        m = -v / u if math.isfinite(v) else math.inf   # image height = m * h
    else:
        fc = -f if curve == "concave" else f
        uc = -u
        inv = 1 / fc - 1 / uc         # 1/v + 1/u = 1/f
        v = math.inf if abs(inv) < 1e-9 else 1 / inv
        m = -v / uc if math.isfinite(v) else math.inf
    return v, m


def _optics(kind: str, params: dict, full: bool) -> dict:
    curve = _choice(params, "type", ("convex", "concave") if kind == "lens" else ("concave", "convex"))
    f = _num(params, "f", lo=1, hi=200)
    u = _num(params, "u", lo=1, hi=400)
    h = _num(params, "h", 2, lo=0.5, hi=50)
    v, m = _image(kind, curve, f, u)
    hi = m * h if math.isfinite(m) else None
    far = not math.isfinite(v) or abs(v) > 6 * max(u, 2 * f)

    # Horizontal extent in cm, then a uniform scale to WIDTH units and a separate vertical scale (not to scale,
    # like textbook figures): straight lines stay straight, so the rays still meet where the formula says.
    xs = [-u, -2 * f, 2 * f]
    if full and not far:
        xs.append(v)
    lo, hi_x = min(xs), max(xs)
    if kind == "mirror":
        hi_x = max(hi_x, 0) + 0.15 * (hi_x - lo + 1)
    span = (hi_x - lo) * 1.2 or 1
    sx = WIDTH / span
    tall = max(h, abs(hi) if (full and hi is not None and not far) else 0, 1)
    sy = (0.42 * WIDTH) / (2 * tall * 1.25)
    X = lambda x: x * sx                       # noqa: E731
    Y = lambda y: y * sy                       # noqa: E731
    left, right = X(lo - 0.1 * span), X(hi_x + 0.1 * span)
    aperture = Y(tall * 1.25)
    ylim = aperture * 1.25

    c = Canvas()
    c.line((left, 0), (right, 0), stroke=0.5)          # principal axis
    if kind == "lens":
        tick_x = [X(m * f) for m in (-2, -1, 1, 2)]
    else:
        side = -1 if curve == "concave" else 1
        tick_x = [X(side * f), X(side * 2 * f)]
    on_tick = lambda x: any(abs(x - tx) < 0.6 for tx in tick_x)   # noqa: E731
    obj_top = (X(-u), Y(h))
    c.arrow((X(-u), 0), obj_top)
    c.text(obj_top, "A", "n")
    c.text((X(-u), 0), "B", "nw" if on_tick(X(-u)) else "s")

    if kind == "lens":
        t = 0.06 * WIDTH
        ys = [aperture * (i / 10) for i in range(-10, 11)]
        if curve == "convex":
            right_edge = [(t * (1 - (y / aperture) ** 2), y) for y in ys]
        else:
            right_edge = [(t * 0.25 + t * 0.8 * (y / aperture) ** 2, y) for y in ys]
        left_edge = [(-x, y) for x, y in reversed(right_edge)]
        c.poly(*right_edge, *left_edge, fill=False)
        c.text((0, 0), "O", "se")
        for mult, name in ((1, "F"), (2, "2F")):
            _tick(c, X(-mult * f), f"{name}₁")
            _tick(c, X(mult * f), f"{name}₂")
        hit = lambda y: (0.0, y)               # noqa: E731  thin lens: rays bend on the lens plane
    else:
        depth = 0.05 * WIDTH * (1 if curve == "concave" else -1)
        sag = lambda y: -depth * (y / aperture) ** 2   # noqa: E731  concave bends towards the object (left)
        ys = [aperture * (i / 12) for i in range(-12, 13)]
        arc = [(sag(y), y) for y in ys]
        c.line(*arc, stroke=1.2)
        for y in ys[::2]:                       # hatching on the back of the mirror
            x = sag(y)
            c.line((x, y), (x + 0.22, y - 0.22), stroke=0.5)
        c.text((0, 0), "P", "se")
        side = -1 if curve == "concave" else 1     # F and C in front (concave) or behind (convex)
        _tick(c, X(side * f), "F")
        _tick(c, X(side * 2 * f), "C")
        hit = lambda y: (sag(y), y)             # noqa: E731

    if not full:
        return c.finish(cm=9.5)

    a = obj_top
    h1 = hit(a[1])                              # ray 1: parallel to the axis
    h2 = (0.0, 0.0)                             # ray 2: through the optical centre / to the pole
    if far:
        # Image at a large distance: the rays leave parallel (drawn to the edge).
        if kind == "lens":
            focus = (X(f if curve == "convex" else -f), 0)
            d1 = (h1[0] - focus[0], h1[1] - focus[1]) if curve == "concave" else (focus[0] - h1[0], focus[1] - h1[1])
            end1 = _extend(h1, d1, right, y_limit=ylim)
            end2 = _extend(h2, (h2[0] - a[0], h2[1] - a[1]), right, y_limit=ylim)
        else:
            focus = (X(-f), 0)
            end1 = _extend(h1, (focus[0] - h1[0], focus[1] - h1[1]), left, y_limit=ylim)
            end2 = _extend(h2, (a[0] - h2[0], -(a[1] - h2[1])), left, y_limit=ylim)
        c.ray(a, h1, end1)
        c.ray(a, h2, end2)
        return c.finish(cm=9.5)

    img_top = (X(v), Y(hi))
    real = (v > 0) if kind == "lens" else (v < 0)
    edge = right if kind == "lens" else left
    for h_pt in (h1, h2):
        if real:
            c.ray(a, h_pt, _extend(h_pt, (img_top[0] - h_pt[0], img_top[1] - h_pt[1]), edge, past=img_top,
                                   y_limit=ylim))
        else:
            c.ray(a, h_pt, _extend(h_pt, (h_pt[0] - img_top[0], h_pt[1] - img_top[1]), edge, y_limit=ylim))
            c.line(h_pt, img_top, dashed=True, stroke=0.6)
    c.arrow((X(v), 0), img_top, dashed=not real)
    c.text(img_top, "A′", "s" if img_top[1] < 0 else "n")
    below = img_top[1] >= 0          # an upright image: B′ would sit under the axis, where the tick labels are
    c.text((X(v), 0), "B′", ("nw" if on_tick(X(v)) else "s") if below else "n")
    return c.finish(cm=9.5)


def _extend(p, d, x_edge, past=None, y_limit=None):
    """Where the ray from p in direction d reaches x = x_edge (or a little past `past`), stopping early at
    |y| = y_limit so steep diverging rays don't stretch the figure."""
    dx, dy = d
    n = math.hypot(dx, dy) or 1
    if past is not None:
        t = math.hypot(past[0] - p[0], past[1] - p[1]) / n + 1.2 / n
    elif abs(dx) < 1e-9 or (x_edge - p[0]) / dx < 0:
        t = 4 / n
    else:
        t = (x_edge - p[0]) / dx
    if y_limit is not None and abs(dy) > 1e-9:
        bound = y_limit if dy > 0 else -y_limit
        t_y = (bound - p[1]) / dy
        if t_y > 0:
            t = min(t, t_y)
    return (p[0] + dx * t, p[1] + dy * t)


# ---------- refraction: glass slab and prism ----------

def _refract(d, n_out, eta):
    """Snell's law in vector form. d: unit direction, n_out: unit normal pointing back towards d's side."""
    cos_i = -(d[0] * n_out[0] + d[1] * n_out[1])
    k = 1 - eta * eta * (1 - cos_i * cos_i)
    if k < 0:
        return None   # total internal reflection
    a = eta * cos_i - math.sqrt(k)
    return (eta * d[0] + a * n_out[0], eta * d[1] + a * n_out[1])


def _angle_arc(c: Canvas, at, a1, a2, r=0.7, label=None):
    """A small arc at `at` from angle a1 to a2 (radians), with an optional label."""
    steps = 10
    pts = [(at[0] + r * math.cos(a1 + (a2 - a1) * i / steps), at[1] + r * math.sin(a1 + (a2 - a1) * i / steps))
           for i in range(steps + 1)]
    c.line(*pts, stroke=0.5)
    if label:
        mid = (a1 + a2) / 2
        c.text((at[0] + (r + 0.35) * math.cos(mid), at[1] + (r + 0.35) * math.sin(mid)), label, "c")


def _angle_between(c: Canvas, at, a, b, label):
    """The smaller arc between directions a and b (radians)."""
    diff = (b - a + math.pi) % (2 * math.pi) - math.pi
    _angle_arc(c, at, a, a + diff, label=label)


def _slab(params: dict, full: bool) -> dict:
    i = math.radians(_num(params, "i", 45, lo=5, hi=80))
    n = _num(params, "n", 1.5, lo=1.1, hi=2.5)
    t = 4.0
    r = math.asin(math.sin(i) / n)
    c = Canvas()
    c.poly((-6, 0), (6, 0), (6, -t), (-6, -t), fill=False)
    p1 = (-1.5, 0.0)
    start = (p1[0] - 4 * math.sin(i), 4 * math.cos(i))
    c.line((p1[0], 2.2), (p1[0], -1.6), dashed=True, stroke=0.5)     # normal at the first surface
    c.ray(start, p1, arrows=True)
    _angle_arc(c, p1, math.pi / 2, math.pi / 2 + i, label="i")
    if full:
        p2 = (p1[0] + t * math.tan(r), -t)
        end = (p2[0] + 4 * math.sin(i), p2[1] - 4 * math.cos(i))
        c.ray(p1, p2, end)
        c.line((p2[0], -t + 1.6), (p2[0], -t - 2.2), dashed=True, stroke=0.5)
        c.line(p1, (p1[0] + t * math.tan(i), -t), dashed=True, stroke=0.5)   # where the ray would have gone
        _angle_arc(c, p1, -math.pi / 2, -math.pi / 2 + r, label="r")
        _angle_arc(c, p2, -math.pi / 2, -math.pi / 2 + i, label="e")
    return c.finish(cm=8)


def _prism(params: dict, full: bool) -> dict:
    A = math.radians(_num(params, "A", 60, lo=20, hi=80))
    i = math.radians(_num(params, "i", 40, lo=10, hi=85))
    n = _num(params, "n", 1.5, lo=1.1, hi=2.5)
    H = 6.0
    b = H * math.tan(A / 2)
    apex, bl, br = (0.0, H), (-b, 0.0), (b, 0.0)
    c = Canvas()
    c.poly(apex, br, bl, fill=False)
    c.text(apex, "A", "n")

    # Left face: from bl to apex. Outward normal points up-left.
    fx, fy = apex[0] - bl[0], apex[1] - bl[1]
    fl = math.hypot(fx, fy)
    n1 = (-fy / fl, fx / fl)
    p1 = (bl[0] + fx * 0.55, bl[1] + fy * 0.55)
    inward = (-n1[0], -n1[1])
    d = (inward[0] * math.cos(i) - inward[1] * math.sin(i), inward[0] * math.sin(i) + inward[1] * math.cos(i))
    start = (p1[0] - 4.5 * d[0], p1[1] - 4.5 * d[1])
    c.line((p1[0] + 1.8 * n1[0], p1[1] + 1.8 * n1[1]), (p1[0] - 1.5 * n1[0], p1[1] - 1.5 * n1[1]),
           dashed=True, stroke=0.5)
    c.ray(start, p1)
    _angle_between(c, p1, math.atan2(n1[1], n1[0]), math.atan2(-d[1], -d[0]), "i")

    inside = _refract(d, n1, 1 / n)
    # Right face: from apex to br; outward normal points up-right.
    gx, gy = br[0] - apex[0], br[1] - apex[1]
    gl = math.hypot(gx, gy)
    n2 = (-gy / gl, gx / gl)
    if n2[0] < 0:
        n2 = (-n2[0], -n2[1])
    # Intersect p1 + s*inside with apex + w*(g)
    det = inside[0] * (-gy) - inside[1] * (-gx)
    s = ((apex[0] - p1[0]) * (-gy) - (apex[1] - p1[1]) * (-gx)) / det
    w = (inside[0] * (apex[1] - p1[1]) - inside[1] * (apex[0] - p1[0])) / det
    if s <= 0 or not 0 < w < 1:
        raise DiagramError("the ray does not reach the second face; use a larger i")
    p2 = (p1[0] + inside[0] * s, p1[1] + inside[1] * s)
    out = _refract(inside, (-n2[0], -n2[1]), n)   # the normal on the inside, where the ray comes from
    if out is None:
        raise DiagramError("total internal reflection at the second face; use a larger i or a smaller A")
    if not full:
        return c.finish(cm=7.5)
    end = (p2[0] + 4.5 * out[0], p2[1] + 4.5 * out[1])
    c.ray(p1, p2, end)
    c.line((p2[0] - 1.5 * n2[0], p2[1] - 1.5 * n2[1]), (p2[0] + 1.8 * n2[0], p2[1] + 1.8 * n2[1]),
           dashed=True, stroke=0.5)
    _angle_between(c, p2, math.atan2(n2[1], n2[0]), math.atan2(out[1], out[0]), "e")
    # Deviation: the incident ray carried on (dashed) against the emergent ray.
    c.line(p1, (p1[0] + 3.5 * d[0], p1[1] + 3.5 * d[1]), dashed=True, stroke=0.5)
    return c.finish(cm=7.5)


# ---------- circuits ----------

_ELEMENT = re.compile(r"^(R\d*|L\d*|A|V|K)(?::([0-9]+(?:\.[0-9]+)?))?$")
SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
SLOT = 1.8   # width of one element along a wire


def _element(tok: str) -> tuple[str, str]:
    m = _ELEMENT.match(tok)
    if not m:
        raise DiagramError(f"unknown circuit element {tok!r}; use R, R1:4, L, A, V or K")
    name, value = m.group(1), m.group(2)
    kind = name[0]
    label = ""
    if kind == "R":
        named = name[1:].translate(SUB)
        if value and named:
            label = f"R{named} = {value} Ω"
        elif value:
            label = f"{value} Ω"
        elif named:
            label = f"R{named}"
    elif kind == "L" and name[1:]:
        label = f"L{name[1:].translate(SUB)}"
    return kind, label


def _parse_parts(text: str) -> list:
    """'R1:4,(R2:6|R3:3+A),K' -> [elem, [branch, branch], elem] where a branch is a list of elements."""
    items, depth, cur = [], 0, ""
    for ch in text + ",":
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            if cur:
                items.append(cur)
            cur = ""
        else:
            cur += ch
        if depth < 0:
            raise DiagramError("unbalanced parentheses in parts=")
    if depth:
        raise DiagramError("unbalanced parentheses in parts=")
    series = []
    for item in items:
        if item.startswith("(") and item.endswith(")"):
            branches = [[_element(t) for t in b.split("+") if t] for b in item[1:-1].split("|")]
            if not 2 <= len(branches) <= 4 or any(not b or len(b) > 3 for b in branches):
                raise DiagramError("a parallel group needs 2-4 branches of 1-3 elements")
            series.append(branches)
        else:
            series.append(_element(item))
    if not 1 <= len(series) <= 6:
        raise DiagramError("parts= needs 1-6 elements in series")
    return series


def _symbol(c: Canvas, kind: str, x: float, y: float, label: str):
    """Element centred at (x, y) on a horizontal wire spanning SLOT; draws its wire stubs too."""
    half = 0.55
    c.line((x - SLOT / 2, y), (x - half, y))
    c.line((x + half, y), (x + SLOT / 2, y))
    if kind == "R":
        pts = [(x - half, y)]
        for k in range(1, 7):
            pts.append((x - half + k * (2 * half) / 7, y + (0.22 if k % 2 else -0.22)))
        pts.append((x + half, y))
        c.line(*pts)
    elif kind in ("A", "V"):
        c.circle((x, y), half * 0.75)
        c.line((x - half, y), (x - half * 0.75, y))
        c.line((x + half * 0.75, y), (x + half, y))
        c.text((x, y), kind, "c")
    elif kind == "L":
        r = half * 0.75
        c.circle((x, y), r)
        c.line((x - half, y), (x - r, y))
        c.line((x + r, y), (x + half, y))
        k = r * 0.7
        c.line((x - k, y - k), (x + k, y + k))
        c.line((x - k, y + k), (x + k, y - k))
    elif kind == "K":
        c.line((x - half, y), (x - 0.25, y))
        c.circle((x - 0.25, y), 0.06, fill=True)
        c.circle((x + 0.3, y), 0.06, fill=True)
        c.line((x - 0.25, y), (x + 0.25, y + 0.35))
        c.line((x + 0.3, y), (x + half, y))
    if label:
        c.text((x, y + 0.35), label, "n")


def _circuit(params: dict) -> dict:
    series = _parse_parts(params.get("parts", ""))
    emf = _label(params.get("E", "E"))
    r = params.get("r")
    widths = [SLOT * max(len(b) for b in item) + 0.8 if isinstance(item, list) else SLOT for item in series]
    spreads = [(len(item) - 1) * 0.65 for item in series if isinstance(item, list)]
    top = max(2.6, (max(spreads) if spreads else 0) + 1.8)
    x = 0.6
    c = Canvas()
    c.line((0, 0), (0, top))
    c.line((0, top), (x, top))
    for item, w in zip(series, widths):
        if isinstance(item, list):
            n = len(item)
            offs = [((n - 1) / 2 - k) * 1.3 for k in range(n)]   # first branch on top
            x0, x1 = x + 0.4, x + w - 0.4
            c.line((x, top), (x0, top))
            c.line((x1, top), (x + w, top))
            c.line((x0, top + offs[0]), (x0, top + offs[-1]))
            c.line((x1, top + offs[0]), (x1, top + offs[-1]))
            c.circle((x0, top), 0.07, fill=True)
            c.circle((x1, top), 0.07, fill=True)
            for branch, dy in zip(item, offs):
                bx = x0
                used = SLOT * len(branch)
                pad = (x1 - x0 - used) / 2
                c.line((bx, top + dy), (bx + pad, top + dy))
                bx += pad
                for kind, label in branch:
                    _symbol(c, kind, bx + SLOT / 2, top + dy, label)
                    bx += SLOT
                c.line((bx, top + dy), (x1, top + dy))
        else:
            _symbol(c, item[0], x + SLOT / 2, top, item[1])
        x += w
    x += 0.6
    c.line((x - 0.6, top), (x, top))
    c.line((x, top), (x, 0))
    # The cell on the bottom wire, + plate (long) on the left as drawn.
    mid = x / 2
    c.line((0, 0), (mid - 0.12, 0))
    c.line((mid + 0.12, 0), (x, 0))
    c.line((mid - 0.12, -0.45), (mid - 0.12, 0.45), stroke=0.8)
    c.line((mid + 0.12, -0.25), (mid + 0.12, 0.25), stroke=2.2)
    c.text((mid, -0.5), emf + (f",  r = {_label(r)}" if r else ""), "s")
    return c.finish(cm=min(11, 3 + 1.2 * x))


# ---------- graphs ----------

def _nice_step(span: float) -> float:
    raw = span / 5
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _fmt(v: float) -> str:
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else f"{v:g}"


def _graph(params: dict) -> dict:
    xl, yl = _label(params.get("x", "x")), _label(params.get("y", "y"))
    if "points" in params:
        pts = []
        for pair in params["points"].split(","):
            try:
                a, b = pair.split(":")
                pts.append((float(a), float(b)))
            except ValueError:
                raise DiagramError(f"points= takes x:y pairs, got {pair!r}") from None
        if not 2 <= len(pts) <= 12:
            raise DiagramError("points= needs 2-12 points")
        dots = True
    elif "k" in params:
        k = _num(params, "k", lo=0.001, hi=1e6)
        xmax = _num(params, "xmax", 10, lo=0.1, hi=1e6)
        x0 = xmax / 8
        pts = [(x0 + (xmax - x0) * s / 40, k / (x0 + (xmax - x0) * s / 40)) for s in range(41)]
        dots = False
    else:
        raise DiagramError("graph needs points=x:y,... or k= (for y = k/x)")
    if any(x < 0 or y < 0 for x, y in pts):
        raise DiagramError("graph values must be zero or positive (first quadrant)")
    xs_max = max(x for x, _ in pts) or 1
    ys_max = max(y for _, y in pts) or 1
    sx_step, sy_step = _nice_step(xs_max), _nice_step(ys_max)
    x_top = math.ceil(xs_max / sx_step) * sx_step
    y_top = math.ceil(ys_max / sy_step) * sy_step
    W, H = 9.0, 6.0
    X = lambda x: x / x_top * W   # noqa: E731
    Y = lambda y: y / y_top * H   # noqa: E731
    c = Canvas()
    c.arrow((0, 0), (W + 0.8, 0))
    c.arrow((0, 0), (0, H + 0.8))
    c.text((W + 0.9, 0), xl, "e")
    c.text((0, H + 0.9), yl, "n")
    c.text((0, 0), "O", "sw")
    v = sx_step
    while v <= x_top + 1e-9:
        c.line((X(v), -0.1), (X(v), 0.1), stroke=0.6)
        c.text((X(v), -0.15), _fmt(v), "s", number=True)
        v += sx_step
    v = sy_step
    while v <= y_top + 1e-9:
        c.line((-0.1, Y(v)), (0.1, Y(v)), stroke=0.6)
        c.text((-0.15, Y(v)), _fmt(v), "w", number=True)
        v += sy_step
    c.line(*[(X(x), Y(y)) for x, y in pts], stroke=1.1)
    if dots:
        for x, y in pts:
            c.circle((X(x), Y(y)), 0.08, fill=True)
    return c.finish(cm=7.5, pad=0.9)


# ---------- shared helpers for phase 2 ----------

def _unit_vec(a):
    return (math.cos(a), math.sin(a))


def _anchor_away(dx: float, dy: float) -> str:
    """Text anchor that puts a label on the side of a point facing direction (dx, dy)."""
    ang = math.degrees(math.atan2(dy, dx)) % 360
    return ["e", "ne", "n", "nw", "w", "sw", "s", "se"][int(((ang + 22.5) % 360) // 45)]


def _right_mark(c: Canvas, at, d1, d2, size=0.32):
    """The small square that marks a right angle at `at` between unit directions d1 and d2."""
    p1 = (at[0] + d1[0] * size, at[1] + d1[1] * size)
    p2 = (p1[0] + d2[0] * size, p1[1] + d2[1] * size)
    p3 = (at[0] + d2[0] * size, at[1] + d2[1] * size)
    c.line(p1, p2, p3, stroke=0.6)


def _hatch(c: Canvas, a, b, side=(0, 1), n=8, size=0.3):
    """A surface (wall, ceiling, floor) from a to b with short hatch lines on `side`."""
    c.line(a, b, stroke=1.2)
    for k in range(n + 1):
        t = k / n
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        c.line((x, y), (x + side[0] * size + size * 0.6, y + side[1] * size), stroke=0.5)


def _coil(c: Canvas, a, b, turns=8, width=0.28):
    """A spring (zigzag) from a to b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy) or 1
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    lead = 0.25
    pts = [a, (a[0] + ux * lead, a[1] + uy * lead)]
    usable = length - 2 * lead
    for k in range(1, 2 * turns):
        s = lead + usable * k / (2 * turns)
        w = width if k % 2 else -width
        pts.append((a[0] + ux * s + px * w, a[1] + uy * s + py * w))
    pts += [(b[0] - ux * lead, b[1] - uy * lead), b]
    c.line(*pts, stroke=0.8)


def _block(c: Canvas, centre, u, n, s, label=""):
    """A square block of side s centred at `centre`, aligned with unit vectors u (along) and n (up)."""
    h = s / 2
    corners = [(centre[0] + sx * h * u[0] + sy * h * n[0], centre[1] + sx * h * u[1] + sy * h * n[1])
               for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    c.poly(*corners, fill=False)
    if label:
        c.text(centre, label, "c")


def _force(c: Canvas, start, direction, length, label):
    ux, uy = direction
    end = (start[0] + ux * length, start[1] + uy * length)
    c.arrow(start, end)
    c.text(end, label, _anchor_away(ux, uy))


def _flag(params: dict, key: str) -> bool:
    return params.get(key, "no").lower() in ("yes", "true", "1", "y")


def _names(params: dict, default: str, count: int) -> list[str]:
    raw = params.get("names", default)
    names = raw.split(",") if "," in raw else list(raw)
    if len(names) != count or any(not n for n in names):
        raise DiagramError(f"names= needs {count} labels, e.g. names={default}")
    return names


def _with_unit(value: str, unit: str) -> str:
    return f"{value} {unit}".strip() if value else ""


# ---------- mechanics ----------

def _incline(params: dict) -> dict:
    theta = math.radians(_num(params, "angle", 30, lo=10, hi=70))
    forces = [f.strip() for f in params.get("forces", "").split(",") if f.strip()]
    allowed = {"W", "N", "f", "F", "components"}
    if set(forces) - allowed:
        raise DiagramError(f"forces= takes some of {', '.join(sorted(allowed))}")
    motion = _choice(params, "motion", ("down", "up"))
    L = 9.0
    base, height = L * math.cos(theta), L * math.sin(theta)
    c = Canvas()
    c.poly((0, 0), (base, 0), (base, height), fill=False)
    _hatch(c, (-0.6, 0), (base + 0.6, 0), side=(0, -1), n=12)
    _angle_arc(c, (0, 0), 0, theta, r=1.4, label=_label(params.get("label", "θ")))
    u, n = (math.cos(theta), math.sin(theta)), (-math.sin(theta), math.cos(theta))
    s = 1.5
    contact = (u[0] * L * 0.5, u[1] * L * 0.5)
    centre = (contact[0] + n[0] * s / 2, contact[1] + n[1] * s / 2)
    _block(c, centre, u, n, s, _label(params.get("m", "m")))
    if "W" in forces:
        _force(c, centre, (0, -1), 2.4, "mg" if params.get("W") is None else _label(params["W"]))
    if "N" in forces:
        _force(c, (centre[0] + n[0] * s / 2, centre[1] + n[1] * s / 2), n, 1.6, "N")
    if "f" in forces:
        d = u if motion == "down" else (-u[0], -u[1])      # friction opposes the motion
        start = (contact[0] + d[0] * s / 2, contact[1] + d[1] * s / 2)
        _force(c, start, d, 1.4, "f")
    if "F" in forces:
        d = u if motion == "up" else (-u[0], -u[1])
        start = (centre[0] + d[0] * s / 2, centre[1] + d[1] * s / 2)
        _force(c, start, d, 1.8, _label(params.get("F", "F")))
    if "components" in forces:
        down_slope = (-u[0], -u[1])
        into = (-n[0], -n[1])
        for d, length, lab in ((down_slope, 2.4 * math.sin(theta), "mg sinθ"),
                               (into, 2.4 * math.cos(theta), "mg cosθ")):
            end = (centre[0] + d[0] * length, centre[1] + d[1] * length)
            c.line(centre, end, dashed=True, stroke=0.7)
            c.arrowhead(end, d, size=0.22)
            c.text(end, lab, _anchor_away(*d))
    return c.finish(cm=8.5)


def _pulley(params: dict) -> dict:
    kind = _choice(params, "type", ("atwood", "table"))
    m1, m2 = _label(params.get("m1", "m₁")), _label(params.get("m2", "m₂"))
    forces = _flag(params, "forces")
    c = Canvas()
    if kind == "atwood":
        r = 0.8
        centre = (0.0, 6.0)
        _hatch(c, (-1.8, 7.6), (1.8, 7.6), side=(0, 1), n=8)
        c.line((0, 7.6), centre)
        steps = 24
        c.line(*[(centre[0] + r * math.cos(2 * math.pi * k / steps), centre[1] + r * math.sin(2 * math.pi * k / steps))
                 for k in range(steps + 1)])
        c.circle(centre, 0.08, fill=True)
        s = 1.4
        for x, y, label, weight in ((-r, 2.4, m1, "m₁g"), (r, 3.4, m2, "m₂g")):
            c.line((x, centre[1]), (x, y + s / 2))
            _block(c, (x, y), (1, 0), (0, 1), s, label)
            if forces:   # the weight is always written m₁g / m₂g; the block shows the mass (e.g. 2kg)
                _force(c, (x, y + s / 2), (0, 1), 1.2, "T")
                _force(c, (x, y - s / 2), (0, -1), 1.4, weight)
    else:
        top = 3.0
        c.poly((-7, top), (0, top), (0, top - 0.35), (-7, top - 0.35), fill=False)   # table top
        c.line((-6.6, top - 0.35), (-6.6, 0))
        c.line((-0.4, top - 0.35), (-0.4, 0))
        r = 0.45
        centre = (0.45, top + 0.45)
        steps = 20
        c.line(*[(centre[0] + r * math.cos(2 * math.pi * k / steps), centre[1] + r * math.sin(2 * math.pi * k / steps))
                 for k in range(steps + 1)])
        c.line((0, top), (centre[0], centre[1]), stroke=0.6)
        s = 1.3
        b1 = (-3.6, top + s / 2)
        _block(c, b1, (1, 0), (0, 1), s, m1)
        c.line((b1[0] + s / 2, centre[1] + r), (centre[0], centre[1] + r))
        hang_x = centre[0] + r
        b2 = (hang_x, 0.6)
        c.line((hang_x, centre[1]), (hang_x, b2[1] + s / 2))
        _block(c, b2, (1, 0), (0, 1), s, m2)
        if forces:
            _force(c, (b1[0] + s / 2, b1[1]), (1, 0), 1.0, "T")
            _force(c, (hang_x, b2[1] + s / 2), (0, 1), 1.0, "T")
            _force(c, (hang_x, b2[1] - s / 2), (0, -1), 1.3, "m₂g")
            if _flag(params, "friction"):
                _force(c, (b1[0] - s / 2, top + 0.1), (-1, 0), 1.0, "f")
    return c.finish(cm=7.5)


def _forces(params: dict) -> dict:
    items = []
    for tok in params.get("list", "").split(","):
        if not tok.strip():
            continue
        try:
            label, angle = tok.rsplit(":", 1)
            items.append((_label(label), float(angle)))
        except ValueError:
            raise DiagramError(f"list= takes label:angle pairs (angle in degrees from the right), got {tok!r}") from None
    if not 1 <= len(items) <= 6:
        raise DiagramError("list= needs 1-6 forces, e.g. list=10N:0,20N:90")
    mags = []
    for label, _ in items:
        m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)", label)
        mags.append(float(m.group(1)) if m else None)
    scale = max((m for m in mags if m), default=None)
    c = Canvas()
    shape = _choice(params, "body", ("box", "dot"))
    if shape == "box":
        _block(c, (0, 0), (1, 0), (0, 1), 1.2)
    else:
        c.circle((0, 0), 0.12, fill=True)
    edge = 0.6 if shape == "box" else 0.12
    for (label, ang), m in zip(items, mags):
        d = _unit_vec(math.radians(ang))
        length = 3.2 * (m / scale) if (m and scale and all(mags)) else 2.6
        length = max(length, 1.2)
        # start at the edge of the box along the force direction
        k = edge / max(abs(d[0]), abs(d[1])) if shape == "box" else edge
        _force(c, (d[0] * k, d[1] * k), d, length, label)
    if _flag(params, "axes"):
        c.line((-4.2, 0), (4.2, 0), dashed=True, stroke=0.4)
        c.line((0, -4.2), (0, 4.2), dashed=True, stroke=0.4)
    return c.finish(cm=6.5)


def _spring(params: dict) -> dict:
    kind = _choice(params, "type", ("horizontal", "vertical"))
    m = _label(params.get("m", "m"))
    c = Canvas()
    s = 1.4
    if kind == "horizontal":
        _hatch(c, (0, 0), (0, 2.4), side=(-1, 0), n=6)
        _hatch(c, (0, 0), (9, 0), side=(0, -1), n=14)
        block = (6.2, s / 2)
        _coil(c, (0, s / 2), (block[0] - s / 2, s / 2))
        _block(c, block, (1, 0), (0, 1), s, m)
        if _flag(params, "stretch"):
            eq = 4.6
            c.line((eq + s / 2, -0.3), (eq + s / 2, s + 0.6), dashed=True, stroke=0.5)
            c.text((eq + s / 2, s + 0.6), "O", "n")
            c.arrow((eq + s / 2, s + 0.3), (block[0] + s / 2, s + 0.3))
            c.text(((eq + block[0]) / 2 + s / 2, s + 0.3), "x", "n")
    else:
        _hatch(c, (-1.6, 7), (1.6, 7), side=(0, 1), n=8)
        block = (0, 2.2)
        _coil(c, (0, 7), (0, block[1] + s / 2))
        _block(c, block, (1, 0), (0, 1), s, m)
        if _flag(params, "stretch"):
            c.line((-1.6, 3.6), (1.6, 3.6), dashed=True, stroke=0.5)
            c.text((1.6, 3.6), "O", "e")
            c.arrow((1.3, 3.6), (1.3, block[1] + s / 2))
            c.text((1.3, (3.6 + block[1] + s / 2) / 2), "x", "e")
    return c.finish(cm=6.5)


def _projectile(params: dict) -> dict:
    theta = math.radians(_num(params, "angle", 45, lo=10, hi=80))
    g = 9.8
    u = _num(params, "u", 20, lo=1, hi=1000)
    R = u * u * math.sin(2 * theta) / g
    H = (u * math.sin(theta)) ** 2 / (2 * g)
    W = 10.0
    k = W / R
    c = Canvas()
    c.arrow((-0.4, 0), (W + 1.0, 0))
    c.arrow((0, -0.4), (0, max(H * k, 2) + 1.4))
    c.text((0, 0), "O", "sw")
    pts = []
    for i in range(41):
        t = i / 40
        x = R * t
        y = x * math.tan(theta) - g * x * x / (2 * u * u * math.cos(theta) ** 2)
        pts.append((x * k, max(y, 0) * k))
    c.line(*pts, stroke=1.0)
    c.arrow((0, 0), (2.2 * math.cos(theta), 2.2 * math.sin(theta)))
    c.text((2.2 * math.cos(theta), 2.2 * math.sin(theta)), "u", "nw")
    _angle_arc(c, (0, 0), 0, theta, r=1.0, label="θ")
    top = (W / 2, H * k)
    c.line((top[0], 0), top, dashed=True, stroke=0.6)
    c.text((top[0], H * k / 2), "H", "e")
    c.text((W / 2, -0.2), "R", "s")
    c.circle((W, 0), 0.07, fill=True)
    return c.finish(cm=8.5)


# ---------- geometry (mathematics) ----------

def _triangle(params: dict) -> dict:
    names = _names(params, "ABC", 3)
    unit = _label(params.get("unit", ""))
    if "right" in params:
        try:
            p, q = (float(x) for x in params["right"].split(","))
        except ValueError:
            raise DiagramError("right= takes the two legs, e.g. right=3,4") from None
        if p <= 0 or q <= 0:
            raise DiagramError("right= legs must be positive")
        B, C, A = (0.0, 0.0), (p, 0.0), (0.0, q)
        side_text = {"a": params["right"].split(",")[0], "c": params["right"].split(",")[1], "b": ""}
    else:
        try:
            a, b, cc = (float(x) for x in params.get("sides", "5,6,7").split(","))
        except ValueError:
            raise DiagramError("sides= takes three lengths a,b,c (BC, CA, AB), e.g. sides=5,6,7") from None
        if min(a, b, cc) <= 0 or a + b <= cc or b + cc <= a or a + cc <= b:
            raise DiagramError("sides= do not make a triangle (each side must be less than the sum of the others)")
        cos_b = (a * a + cc * cc - b * b) / (2 * a * cc)
        B, C = (0.0, 0.0), (a, 0.0)
        A = (cc * cos_b, cc * math.sqrt(max(0.0, 1 - cos_b * cos_b)))
        raw = params.get("sides", "5,6,7").split(",")
        side_text = {"a": raw[0], "b": raw[1], "c": raw[2]}
    # scale to a comfortable size
    span = max(abs(C[0] - B[0]), abs(A[0] - B[0]), abs(A[0] - C[0]), A[1]) or 1
    k = 7.0 / span
    A, B, C = ((A[0] * k, A[1] * k), (B[0] * k, B[1] * k), (C[0] * k, C[1] * k))
    pts = {names[0]: A, names[1]: B, names[2]: C}
    c = Canvas()
    c.poly(A, B, C, fill=False)
    centroid = ((A[0] + B[0] + C[0]) / 3, (A[1] + B[1] + C[1]) / 3)
    for name, p in pts.items():
        c.text(p, name, _anchor_away(p[0] - centroid[0], p[1] - centroid[1]))
    for name, p in pts.items():   # right angle marks
        others = [q for n2, q in pts.items() if n2 != name]
        d1 = _norm((others[0][0] - p[0], others[0][1] - p[1]))
        d2 = _norm((others[1][0] - p[0], others[1][1] - p[1]))
        if abs(d1[0] * d2[0] + d1[1] * d2[1]) < 0.02:
            _right_mark(c, p, d1, d2)
    if params.get("lengths", "yes").lower() != "no":
        for key, (p, q) in (("a", (B, C)), ("b", (C, A)), ("c", (A, B))):
            if side_text.get(key):
                mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
                c.text(mid, _with_unit(side_text[key], unit), _anchor_away(mid[0] - centroid[0], mid[1] - centroid[1]),
                       number=True)
    spare = iter(l for l in "DEFGPQ" if l not in names)
    for what in ("altitude", "median", "bisector"):
        for vertex in [v for v in params.get(what, "").split(",") if v]:
            if vertex not in pts:
                raise DiagramError(f"{what}= names a vertex: one of {', '.join(names)}")
            v = pts[vertex]
            p, q = [pts[n2] for n2 in names if n2 != vertex]
            if what == "median":
                foot = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            elif what == "altitude":
                dx, dy = q[0] - p[0], q[1] - p[1]
                t = ((v[0] - p[0]) * dx + (v[1] - p[1]) * dy) / (dx * dx + dy * dy)
                foot = (p[0] + t * dx, p[1] + t * dy)
                if not 0 <= t <= 1:
                    c.line(p if t < 0 else q, foot, dashed=True, stroke=0.6)   # extend the base
            else:
                lp, lq = math.dist(v, p), math.dist(v, q)
                t = lp / (lp + lq)
                foot = (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
            c.line(v, foot, stroke=0.8)
            if what == "altitude":
                _right_mark(c, foot, _norm((v[0] - foot[0], v[1] - foot[1])), _norm((q[0] - p[0], q[1] - p[1])))
            label = next(spare, "D")
            c.text(foot, label, _anchor_away(foot[0] - v[0], foot[1] - v[1]))
    return c.finish(cm=7)


def _norm(d):
    n = math.hypot(*d) or 1
    return (d[0] / n, d[1] / n)


def _circle_shape(c: Canvas, centre, r, steps=72):
    c.line(*[(centre[0] + r * math.cos(2 * math.pi * k / steps), centre[1] + r * math.sin(2 * math.pi * k / steps))
             for k in range(steps + 1)], stroke=1.0)


def _circle(params: dict) -> dict:
    feature = _choice(params, "feature", ("chord", "angles", "cyclic", "tangent", "tangents", "diameter"))
    r = 4.0
    O = (0.0, 0.0)
    at = lambda deg: (r * math.cos(math.radians(deg)), r * math.sin(math.radians(deg)))   # noqa: E731
    c = Canvas()
    _circle_shape(c, O, r)
    c.circle(O, 0.07, fill=True)
    c.text(O, "O", "sw")

    def point(p, name):
        c.circle(p, 0.06, fill=True)
        c.text(p, name, _anchor_away(p[0] - O[0], p[1] - O[1]))

    if feature == "chord":
        A, B = at(210), at(330)
        M = ((A[0] + B[0]) / 2, (A[1] + B[1]) / 2)
        c.line(A, B)
        c.line(O, M, stroke=0.8)
        _right_mark(c, M, (0, 1), (1, 0))
        c.line(O, B, dashed=True, stroke=0.6)
        point(A, "A"); point(B, "B")
        c.text(M, "M", "s")
    elif feature == "angles":
        A, B, C = at(200), at(340), at(95)
        c.line(O, A); c.line(O, B); c.line(C, A); c.line(C, B)
        point(A, "A"); point(B, "B"); point(C, "C")
        _angle_between(c, O, math.atan2(A[1], A[0]), math.atan2(B[1], B[0]), None)
        _angle_between(c, C, math.atan2(A[1] - C[1], A[0] - C[0]), math.atan2(B[1] - C[1], B[0] - C[0]), None)
    elif feature == "cyclic":
        names = ["A", "B", "C", "D"]
        pts = [at(d) for d in (120, 210, 320, 40)]
        c.poly(*pts, fill=False)
        for p, n in zip(pts, names):
            point(p, n)
        if _flag(params, "diagonals"):
            c.line(pts[0], pts[2], stroke=0.6); c.line(pts[1], pts[3], stroke=0.6)
    elif feature == "tangent":
        P = at(300)
        d = (-math.sin(math.radians(300)), math.cos(math.radians(300)))   # tangent direction
        c.line((P[0] - 4 * d[0], P[1] - 4 * d[1]), (P[0] + 4 * d[0], P[1] + 4 * d[1]))
        c.line(O, P)
        _right_mark(c, P, _norm((O[0] - P[0], O[1] - P[1])), d)
        point(P, "P")
        c.text((P[0] + 3.6 * d[0], P[1] + 3.6 * d[1]), "Q", "e")
    elif feature == "tangents":
        dist = 2.2 * r
        P = (dist, 0.0)
        a = math.acos(r / dist)
        A, B = (r * math.cos(a), r * math.sin(a)), (r * math.cos(-a), r * math.sin(-a))
        c.line(P, A); c.line(P, B); c.line(O, A); c.line(O, B)
        c.line(O, P, dashed=True, stroke=0.6)
        _right_mark(c, A, _norm((O[0] - A[0], O[1] - A[1])), _norm((P[0] - A[0], P[1] - A[1])))
        _right_mark(c, B, _norm((O[0] - B[0], O[1] - B[1])), _norm((P[0] - B[0], P[1] - B[1])))
        point(A, "A"); point(B, "B")
        c.circle(P, 0.06, fill=True)
        c.text(P, "P", "e")
    else:   # diameter: angle in a semicircle
        A, B, C = at(180), at(0), at(65)
        c.line(A, B); c.line(A, C); c.line(C, B)
        _right_mark(c, C, _norm((A[0] - C[0], A[1] - C[1])), _norm((B[0] - C[0], B[1] - C[1])))
        point(A, "A"); point(B, "B"); point(C, "C")
    return c.finish(cm=5.5)


def _ellipse(c: Canvas, centre, rx, ry, a1=0.0, a2=2 * math.pi, dashed=False, steps=48):
    pts = [(centre[0] + rx * math.cos(a1 + (a2 - a1) * k / steps), centre[1] + ry * math.sin(a1 + (a2 - a1) * k / steps))
           for k in range(steps + 1)]
    c.line(*pts, dashed=dashed, stroke=0.6 if dashed else 1.0)


def _solid(params: dict) -> dict:
    kind = _choice(params, "type", ("cylinder", "cone", "sphere", "hemisphere", "cuboid", "cube"))
    unit = _label(params.get("unit", ""))
    lab = lambda key, sym: f"{sym} = {_with_unit(params[key], unit)}" if params.get(key) else sym   # noqa: E731
    c = Canvas()
    R, Hh = 2.6, 5.0
    ry = R * 0.32
    if kind == "cylinder":
        _ellipse(c, (0, Hh), R, ry)
        _ellipse(c, (0, 0), R, ry, math.pi, 2 * math.pi)
        _ellipse(c, (0, 0), R, ry, 0, math.pi, dashed=True)
        c.line((-R, 0), (-R, Hh)); c.line((R, 0), (R, Hh))
        c.line((0, Hh), (R, Hh), stroke=0.7)
        c.text((R / 2, Hh), lab("r", "r"), "n", number=True)
        c.text((R, Hh / 2), lab("h", "h"), "e", number=True)
    elif kind == "cone":
        apex = (0, Hh)
        _ellipse(c, (0, 0), R, ry, math.pi, 2 * math.pi)
        _ellipse(c, (0, 0), R, ry, 0, math.pi, dashed=True)
        c.line((-R, 0), apex); c.line((R, 0), apex)
        c.line(apex, (0, 0), dashed=True, stroke=0.6)
        c.line((0, 0), (R, 0), stroke=0.7)
        _right_mark(c, (0, 0), (0, 1), (1, 0), size=0.25)
        c.text((R / 2, 0), lab("r", "r"), "s", number=True)
        c.text((0, Hh / 2), lab("h", "h"), "w", number=True)
        if params.get("l") or _flag(params, "slant"):
            c.text((R / 2 + 0.2, Hh / 2), lab("l", "l"), "e", number=True)
    elif kind in ("sphere", "hemisphere"):
        if kind == "sphere":
            _circle_shape(c, (0, 0), R)
            _ellipse(c, (0, 0), R, ry, math.pi, 2 * math.pi)
            _ellipse(c, (0, 0), R, ry, 0, math.pi, dashed=True)
        else:
            c.line(*[(R * math.cos(math.pi * k / 36), R * math.sin(math.pi * k / 36)) for k in range(37)], stroke=1.0)
            _ellipse(c, (0, 0), R, ry)
        c.circle((0, 0), 0.06, fill=True)
        c.line((0, 0), (R, 0), stroke=0.7)
        c.text((R / 2, 0), lab("r", "r"), "s", number=True)
        c.text((0, 0), "O", "nw")
    else:
        if kind == "cube":
            a = params.get("a")
            params = {**params, "l": a, "b": a, "h": a} if a else params
        L, B, H = 5.0, 2.2, (3.2 if kind == "cuboid" else 5.0)
        if kind == "cube":
            B = 2.2
        dx, dy = B * 0.7, B * 0.5
        f = [(0, 0), (L, 0), (L, H), (0, H)]
        bk = [(x + dx, y + dy) for x, y in f]
        c.poly(*f, fill=False)
        c.line(f[1], bk[1]); c.line(f[2], bk[2]); c.line(f[3], bk[3])
        c.line(bk[1], bk[2]); c.line(bk[2], bk[3])
        c.line(f[0], bk[0], dashed=True, stroke=0.6)
        c.line(bk[0], bk[1], dashed=True, stroke=0.6)
        c.line(bk[0], bk[3], dashed=True, stroke=0.6)
        c.text((L / 2, 0), lab("l", "l"), "s", number=True)
        c.text((L + dx / 2, dy / 2), lab("b", "b"), "se", number=True)
        c.text((0, H / 2), lab("h", "h"), "w", number=True)
    return c.finish(cm=5.5)


def _coord(params: dict) -> dict:
    pts = []
    for tok in params.get("points", "").split(","):
        if not tok.strip():
            continue
        try:
            name, x, y = tok.split(":")
            pts.append((name, float(x), float(y)))
        except ValueError:
            raise DiagramError(f"points= takes name:x:y, e.g. points=A:2:3,B:-1:4; got {tok!r}") from None
    if not 1 <= len(pts) <= 8:
        raise DiagramError("points= needs 1-8 points")
    lim = max(5, math.ceil(max(max(abs(x), abs(y)) for _, x, y in pts)) + 1)
    if lim > 20:
        raise DiagramError("coordinates must lie within ±19")
    k = 4.5 / lim
    c = Canvas()
    c.arrow((-lim * k - 0.3, 0), (lim * k + 0.5, 0))
    c.arrow((0, -lim * k - 0.3), (0, lim * k + 0.5))
    c.arrowhead((-lim * k - 0.3, 0), (-1, 0))
    c.arrowhead((0, -lim * k - 0.3), (0, -1))
    c.text((lim * k + 0.5, 0), "X", "e"); c.text((-lim * k - 0.3, 0), "X′", "w")
    c.text((0, lim * k + 0.5), "Y", "n"); c.text((0, -lim * k - 0.3), "Y′", "s")
    c.text((0, 0), "O", "sw")
    step = 1 if lim <= 8 else 2
    for v in range(-lim + 1, lim):
        if v == 0 or v % step:
            continue
        c.line((v * k, -0.08), (v * k, 0.08), stroke=0.5)
        c.line((-0.08, v * k), (0.08, v * k), stroke=0.5)
        if _flag(params, "numbers"):
            c.text((v * k, -0.1), _fmt(v), "s", number=True)
            c.text((-0.1, v * k), _fmt(v), "w", number=True)
    where = {}
    for name, x, y in pts:
        p = (x * k, y * k)
        where[name] = p
        c.circle(p, 0.08, fill=True)
        c.text(p, f"{name}({_fmt(x)}, {_fmt(y)})" if _flag(params, "values") else name,
               _anchor_away(x or 1, y or 1), number=True)
    for pair in [j for j in params.get("join", "").split(",") if j]:
        if pair == "all":
            loop = [where[n] for n, _, _ in pts] + [where[pts[0][0]]]
            c.line(*loop, stroke=0.9)
            continue
        if len(pair) != 2 or pair[0] not in where or pair[1] not in where:
            raise DiagramError(f"join= takes pairs of point names like AB,BC (or all); got {pair!r}")
        c.line(where[pair[0]], where[pair[1]], stroke=0.9)
    return c.finish(cm=7)


# ---------- entry points ----------

def figure(spec: str, force_full: bool = False) -> dict:
    """Shapes for a diagram spec; raises DiagramError (a ValueError) with a message the model can act on."""
    kind, params = parse(spec)
    show = params.get("show", "full").lower()
    if show not in ("setup", "full"):
        raise DiagramError("show= must be setup or full")
    full = force_full or show == "full"
    try:
        if kind in ("lens", "mirror"):
            return _optics(kind, params, full)
        if kind == "slab":
            return _slab(params, full)
        if kind == "prism":
            return _prism(params, full)
        if kind == "circuit":
            return _circuit(params)
        if kind == "graph":
            return _graph(params)
        return {"incline": _incline, "pulley": _pulley, "forces": _forces, "spring": _spring,
                "projectile": _projectile, "triangle": _triangle, "circle": _circle, "solid": _solid,
                "coord": _coord}[kind](params)
    except DiagramError:
        raise
    except (ValueError, ZeroDivisionError, OverflowError) as e:
        raise DiagramError(f"{kind}: {e}") from None


def key_figure(spec: str) -> dict | None:
    """The full figure for the answer key, when the question itself shows only the set-up."""
    kind, params = parse(spec)
    if params.get("show", "full").lower() != "setup":
        return None
    return figure(spec, force_full=True)


def attach_figures(paper: dict) -> dict:
    """Add "figure" / "figure_key" shapes to every question that has a diagram (for the template and the web)."""
    for section in paper.get("sections", []):
        for q in section.get("questions", []):
            for item in (q, q.get("or_question")):
                if item and item.get("diagram"):
                    try:
                        item["figure"] = figure(item["diagram"])
                        item["figure_key"] = key_figure(item["diagram"])
                    except DiagramError:
                        item["figure"] = item["figure_key"] = None
                        continue
                    if _is_small(item):
                        # A 1-2 mark question: a smaller figure beside the text, not a half-page one under it.
                        item["figure"]["cm"] = round(item["figure"]["cm"] * SMALL_SCALE, 2)
                        item["figure"]["side"] = 1
    return paper


SMALL_TYPES = {"mcq", "very_short", "fill_blank", "true_false", "match"}
SMALL_SCALE = 0.62


def _is_small(q: dict) -> bool:
    return not q.get("parts") and (q.get("type") in SMALL_TYPES or (q.get("marks") or 0) <= 2)


# One line of syntax per kind, for the user prompt (only the kinds a subject uses are sent).
KIND_HELP = {
    "lens": "lens type=convex|concave f=<focal length cm> u=<object distance cm> h=<object height cm> show=setup|full",
    "mirror": "mirror type=concave|convex f=<cm> u=<cm> h=<cm> show=setup|full",
    "slab": "slab i=<angle of incidence°> n=<refractive index> show=setup|full",
    "prism": "prism A=<prism angle°> i=<angle of incidence°> n=<refractive index> show=setup|full",
    "circuit": "circuit E=<cell label, e.g. 6V> r=<internal resistance label, optional> parts=<elements in series, "
               "comma-separated>: R:<ohms> resistor (R1:<ohms> names it R₁), L bulb, A ammeter, V voltmeter, K key; "
               "a parallel group is (branch|branch) and a branch may chain elements with +, e.g. parts=R1:4,(R2:6|R3:3+A),K",
    "graph": "graph x=<x-axis label> y=<y-axis label> then points=x:y,x:y,... (straight segments) or k=<k> xmax=<x> "
             "(y = k/x); first quadrant only",
    "incline": "incline angle=<°> m=<block label> forces=<some of W,N,f,F,components> motion=down|up "
               "(f opposes the motion; components draws mg sinθ and mg cosθ)",
    "pulley": "pulley type=atwood|table m1=<label> m2=<label> forces=yes|no friction=yes|no (table: m1 on the table, "
              "m2 hanging)",
    "forces": "forces list=<label:angle,...> (angle in degrees anticlockwise from the right; numeric labels like 10N "
              "set the arrow lengths) body=box|dot axes=yes|no",
    "spring": "spring type=horizontal|vertical m=<block label> stretch=yes|no (stretch marks the equilibrium O and x)",
    "projectile": "projectile u=<speed> angle=<°> (draws the path with u, θ, H and R marked)",
    "triangle": "triangle sides=<BC,CA,AB> or right=<BC,AB> (right angle at B) names=ABC unit=<as in the question> "
                "lengths=yes|no altitude=<vertex> median=<vertex> bisector=<vertex>",
    "circle": "circle feature=chord|angles|cyclic|tangent|tangents|diameter diagonals=yes|no (fixed labelled figures: "
              "chord AB with OM ⟂ AB; angles AOB and ACB; cyclic ABCD; tangent at P; tangents PA, PB from P; "
              "diameter AB with C on the circle)",
    "solid": "solid type=cylinder|cone|sphere|hemisphere|cuboid|cube r= h= l= b= a= unit=<as in the question> "
             "(given values are written on the figure; leave out the ones the student must find)",
    "coord": "coord points=A:2:3,B:-1:4 join=AB,BC|all values=yes|no numbers=yes|no (axes through O in all quadrants)",
}
SUBJECT_KINDS = {
    "physics": ("lens", "mirror", "slab", "prism", "circuit", "graph", "incline", "pulley", "forces", "spring",
                "projectile"),
    "physical_science": ("lens", "mirror", "slab", "prism", "circuit", "graph", "incline", "pulley", "forces",
                         "spring", "projectile"),
    "mathematics": ("triangle", "circle", "solid", "coord", "graph"),
}


def prompt_help(subject: str) -> str | None:
    """The figure syntax for this subject's prompt, or None if the subject has no figures."""
    kinds = SUBJECT_KINDS.get(subject)
    if not kinds:
        return None
    lines = ["Figures: a question that needs a figure sets \"diagram\" to ONE line in this syntax; the server draws "
             "it exactly, so refer to it in the text (\"in the figure\"). Otherwise \"diagram\" is null."]
    lines += [f"- {KIND_HELP[k]}" for k in kinds]
    lines.append("Labels use _ for spaces, e.g. x=V_(cm³). Write units as the question does (e.g. unit=সেমি. in a "
                 "Bengali maths paper). Write values on the figure only when the question gives them; never put the "
                 "answer on the figure. Leave out options you don't need.")
    if "lens" in kinds:
        lines.append("show=setup draws only the arrangement (object, lens/mirror, F, 2F) for \"draw the ray diagram\" "
                     "or \"find the image\" questions; the answer key then gets the full ray diagram. show=full draws "
                     "the rays and the image.")
    lines.append("Give a question a figure wherever a WB textbook or board paper would print one, in ANY section: "
                 "MCQs and very short questions too (e.g. \"চিত্রে ∠ACB-এর মান কত?\" with four options, \"চিত্রের "
                 "বর্তনীতে তুল্য রোধ কত?\", \"লেখচিত্রটি কোন সূত্র মেনে চলে?\"), as well as short and long ones: "
                 "geometry proofs (\"প্রমাণ করো\") and questions about a particular circle, triangle, solid or set of "
                 "points; ray-diagram, circuit, inclined-plane, pulley and force problems; graphs to read. Spread "
                 "figures across the sections; a typical paper has 3-6. Definitions, statements and plain calculations "
                 "need none.")
    return "\n".join(lines)
