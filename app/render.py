"""Turn a validated Paper into PDFs with the Typst CLI."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Literal

from app import diagrams
from app.boards import BOARD_NAMES
from app.config import Settings, get_settings
from app.models import Paper

Mode = Literal["paper", "key"]


class RenderError(Exception):
    pass


def _paper_data(paper: Paper, math_as_text: bool = False) -> dict:
    data = diagrams.attach_figures(paper.model_dump(mode="json"))
    data["board_name"] = BOARD_NAMES[paper.board][paper.language]
    if math_as_text:
        # Fallback when an LLM-supplied math expression doesn't compile: show it as plain text.
        for section in data["sections"]:
            for q in section["questions"]:
                for item in (q, q.get("or_question")):
                    if item and item.get("math"):
                        item["text"] = f'{item["text"]}  ({item["math"]})'
                        item["math"] = None
    return data


def _compile(job_dir: Path, mode: Mode, settings: Settings) -> Path:
    out = job_dir / f"{mode}.pdf"
    cmd = [
        settings.typst_bin, "compile",
        "--root", str(job_dir),
        "--input", f"mode={mode}",
        "--diagnostic-format", "short",
    ]
    if settings.fonts_dir.is_dir() and any(settings.fonts_dir.iterdir()):
        cmd += ["--font-path", str(settings.fonts_dir)]
    cmd += [str(job_dir / "paper.typ"), str(out)]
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


def _has_math(paper: Paper) -> bool:
    return any(
        item.math
        for s in paper.sections
        for q in s.questions
        for item in (q, q.or_question)
        if item is not None
    )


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

    def write(math_as_text: bool) -> None:
        (job_dir / "paper.json").write_text(
            json.dumps(_paper_data(paper, math_as_text), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    write(math_as_text=False)
    try:
        return {mode: _compile(job_dir, mode, settings) for mode in modes}
    except RenderError:
        if not _has_math(paper):
            raise
        write(math_as_text=True)
        return {mode: _compile(job_dir, mode, settings) for mode in modes}
