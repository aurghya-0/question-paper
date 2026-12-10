"""Chapter lists per class and subject (data in app/syllabus/*.json), used by the form's chapter picker, the prompt
(which chapters to cover and the exact names to tag questions with) and so the question bank's chapter filter.

Classes 11-12 come from the WBCHSE subject syllabus PDFs (basis "official", each chapter tagged with its semester).
Classes 5-10 were written from the state textbooks (basis "textbook") or as main topics only (basis "topics"), and
must be checked by a teacher: see "basis_note" in each file.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

DATA_DIR = Path(__file__).parent / "syllabus"
Basis = Literal["official", "textbook", "topics"]


@lru_cache
def _data() -> dict[int, dict[str, dict]]:
    out: dict[int, dict[str, dict]] = {}
    for name in ("wbbse.json", "wbchse.json"):
        raw = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
        for cls, subjects in raw["classes"].items():
            out.setdefault(int(cls), {}).update(subjects)
    return out


def entry(class_level: int, subject: str) -> dict | None:
    return _data().get(class_level, {}).get(subject)


def chapters(class_level: int, subject: str, language: str = "bn", semester: int | None = None) -> list[str]:
    """Chapter names in the paper language; for a WBCHSE semester, only that semester's chapters."""
    e = entry(class_level, subject)
    if not e:
        return []
    key = "en" if language == "en" else "bn"
    return [c[key] for c in e["chapters"] if semester is None or c["semester"] in (None, semester)]


def for_form(class_level: int, subject: str, language: str, semester: int | None) -> dict:
    """What the form's chapter picker needs."""
    e = entry(class_level, subject)
    return {
        "basis": e["basis"] if e else None,
        "book": e.get("book") if e else None,
        "chapters": chapters(class_level, subject, language, semester),
    }
