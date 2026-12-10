"""Turn a validated Paper into PDFs with the Typst CLI."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Literal

from app import diagrams, mathtext
from app.boards import BOARD_NAMES
from app.config import Settings, get_settings
from app.models import Paper

Mode = Literal["paper", "key"]


class RenderError(Exception):
    pass


def _items(data: dict):
    for section in data["sections"]:
        for q in section["questions"]:
            for item in (q, q.get("or_question")):
                if item:
                    yield item


def _texts(item: dict, fn) -> None:
    """Apply fn to every string of a question that may carry inline math."""
    for key in ("text", "answer"):
        if item.get(key):
            item[key] = fn(item[key])
    if item.get("options"):
        item["options"] = [fn(o) for o in item["options"]]
    for part in item.get("parts") or []:
        part["text"], part["answer"] = fn(part["text"]), fn(part["answer"])


def _paper_data(paper: Paper, bad_math: frozenset[str] = frozenset()) -> dict:
    """paper.json for the template. Math is tidied (mathtext.tidy); any expression in bad_math (it failed to
    compile) is shown as plain text instead, so one bad expression never costs the rest of the paper its math."""
    data = diagrams.attach_figures(paper.model_dump(mode="json"))
    data["board_name"] = BOARD_NAMES[paper.board][paper.language]

    def inline(body: str) -> str:
        expr = mathtext.tidy(body)
        return mathtext.as_text(expr) if expr in bad_math or not mathtext.safe(expr) else f"${expr}$"

    for item in _items(data):
        _texts(item, lambda s: mathtext.map_inline(s, inline))
        if item.get("math"):
            expr = mathtext.tidy(item["math"])
            if expr in bad_math or not mathtext.safe(expr):
                item["text"] = f'{item["text"]}  ({mathtext.as_text(expr)})'
                item["math"] = None
            else:
                item["math"] = expr
    return data


def _math_in(data: dict) -> list[str]:
    found: dict[str, None] = {}
    for item in _items(data):
        if item.get("math"):
            found[item["math"]] = None

        def note(s: str) -> str:
            for expr in mathtext.segments(s):
                found[expr] = None
            return s

        _texts(item, note)
    return list(found)


def _failing_math(exprs: list[str], job_dir: Path, settings: Settings) -> set[str]:
    """The expressions that don't compile, found by compiling them in halves (a few small typst runs)."""
    probe, listing = job_dir / "math-probe.typ", job_dir / "math-probe.json"
    probe.write_text('#for s in json("math-probe.json") { $#eval(s, mode: "math")$ }\n', encoding="utf-8")

    def ok(group: list[str]) -> bool:
        listing.write_text(json.dumps(group, ensure_ascii=False), encoding="utf-8")
        try:
            _compile(job_dir, "probe", settings, source=probe)
            return True
        except RenderError:
            return False

    def bad(group: list[str]) -> set[str]:
        if ok(group):
            return set()
        if len(group) == 1:
            return set(group)
        mid = len(group) // 2
        return bad(group[:mid]) | bad(group[mid:])

    try:
        return bad(exprs)
    finally:
        for f in (probe, listing, job_dir / "probe.pdf"):
            f.unlink(missing_ok=True)


def _compile(job_dir: Path, mode: str, settings: Settings, source: Path | None = None) -> Path:
    out = job_dir / f"{mode}.pdf"
    cmd = [
        settings.typst_bin, "compile",
        "--root", str(job_dir),
        "--input", f"mode={mode}",
        "--diagnostic-format", "short",
    ]
    if settings.fonts_dir.is_dir() and any(settings.fonts_dir.iterdir()):
        cmd += ["--font-path", str(settings.fonts_dir)]
    cmd += [str(source or job_dir / "paper.typ"), str(out)]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", timeout=settings.typst_timeout_seconds
        )
    except subprocess.TimeoutExpired as e:
        raise RenderError(f"typst timed out after {settings.typst_timeout_seconds}s") from e
    except FileNotFoundError as e:
        raise RenderError(f"typst binary not found: {settings.typst_bin}") from e
    if result.returncode != 0 or not out.exists():
        raise RenderError(result.stderr.strip() or "typst failed without output")
    return out


def render_paper(
    paper: Paper,
    job_dir: Path,
    modes: tuple[Mode, ...] = ("paper", "key"),
    settings: Settings | None = None,
) -> dict[str, Path]:
    """Write paper.json + template into job_dir and compile each mode. Returns {mode: pdf_path}."""
    settings = settings or get_settings()
    job_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(settings.template_path, job_dir / "paper.typ")

    def write(bad_math: frozenset[str] = frozenset()) -> dict:
        data = _paper_data(paper, bad_math)
        (job_dir / "paper.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data

    data = write()
    try:
        return {mode: _compile(job_dir, mode, settings) for mode in modes}
    except RenderError:
        exprs = _math_in(data)
        if not exprs:
            raise
        # The model's math is the usual suspect: show only the expressions that fail as plain text
        # (or all of them, if each compiles alone and the paper still fails).
        bad = _failing_math(exprs, job_dir, settings) or set(exprs)
        write(frozenset(bad))
        return {mode: _compile(job_dir, mode, settings) for mode in modes}
