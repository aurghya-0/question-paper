"""West Bengal board rules, kept as data so a teacher can correct them without touching logic.

TODO: confirm patterns and subject lists against current official WBBSE / WBCHSE sample papers.
"""

from dataclasses import dataclass
from typing import Literal

Board = Literal["WBBSE", "WBCHSE"]

BOARD_CLASSES: dict[str, range] = {
    "WBBSE": range(5, 11),   # Class 5-10 (Class 10 = Madhyamik)
    "WBCHSE": range(11, 13),  # Class 11-12 (Higher Secondary)
}

BOARD_NAMES = {
    "WBBSE": {
        "bn": "পশ্চিমবঙ্গ মধ্যশিক্ষা পর্ষদ",
        "en": "West Bengal Board of Secondary Education",
    },
    "WBCHSE": {
        "bn": "পশ্চিমবঙ্গ উচ্চ মাধ্যমিক শিক্ষা সংসদ",
        "en": "West Bengal Council of Higher Secondary Education",
    },
}

# Subject: (Bengali name, English name). The paper language for English-language subjects is English.
SUBJECTS_SECONDARY = {
    "bengali": ("বাংলা", "Bengali"),
    "english": ("ইংরেজি", "English"),
    "mathematics": ("গণিত", "Mathematics"),
    "physical_science": ("ভৌতবিজ্ঞান", "Physical Science"),
    "life_science": ("জীবনবিজ্ঞান", "Life Science"),
    "history": ("ইতিহাস", "History"),
    "geography": ("ভূগোল", "Geography"),
    "environment": ("আমাদের পরিবেশ", "Our Environment"),
}

SUBJECTS_HIGHER_SECONDARY = {
    "bengali": ("বাংলা", "Bengali"),
    "english": ("ইংরেজি", "English"),
    "mathematics": ("গণিত", "Mathematics"),
    "physics": ("পদার্থবিদ্যা", "Physics"),
    "chemistry": ("রসায়ন", "Chemistry"),
    "biology": ("জীববিদ্যা", "Biology"),
    "history": ("ইতিহাস", "History"),
    "geography": ("ভূগোল", "Geography"),
    "political_science": ("রাষ্ট্রবিজ্ঞান", "Political Science"),
    "economics": ("অর্থনীতি", "Economics"),
    "philosophy": ("দর্শন", "Philosophy"),
    "education": ("শিক্ষাবিজ্ঞান", "Education"),
    "computer_science": ("কম্পিউটার বিজ্ঞান", "Computer Science"),
}

# Subjects whose paper is written in English even in Bengali-medium schools.
ENGLISH_LANGUAGE_SUBJECTS = {"english"}


def board_for_class(class_level: int) -> Board:
    for board, classes in BOARD_CLASSES.items():
        if class_level in classes:
            return board  # type: ignore[return-value]
    raise ValueError(f"Class {class_level} is not covered by WBBSE or WBCHSE (5-12)")


def subjects_for_class(class_level: int) -> dict[str, tuple[str, str]]:
    if class_level <= 4:
        return {}
    if class_level <= 5:
        # Primary-level Class 5 uses "Our Environment" instead of separate sciences/social studies.
        keep = {"bengali", "english", "mathematics", "environment"}
        return {k: v for k, v in SUBJECTS_SECONDARY.items() if k in keep}
    if class_level <= 10:
        return {k: v for k, v in SUBJECTS_SECONDARY.items() if k != "environment"}
    return SUBJECTS_HIGHER_SECONDARY


def default_language(subject: str) -> Literal["bn", "en"]:
    return "en" if subject in ENGLISH_LANGUAGE_SUBJECTS else "bn"


def subject_name(subject: str, class_level: int, language: str) -> str:
    bn, en = subjects_for_class(class_level)[subject]
    return bn if language == "bn" else en


FULL_SYLLABUS_LABEL = {"bn": "সম্পূর্ণ পাঠ্যক্রম", "en": "Full syllabus"}


SECTION_TITLES = {
    "bn": ["বিভাগ - ক", "বিভাগ - খ", "বিভাগ - গ", "বিভাগ - ঘ", "বিভাগ - ঙ"],
    "en": ["Group - A", "Group - B", "Group - C", "Group - D", "Group - E"],
}


@dataclass(frozen=True)
class SectionPlan:
    title: str
    kind: str          # description for the prompt
    marks_each: int
    count: int         # questions that count towards the total
    extra: int = 0     # extra questions for "answer any N" (attempt = count)
    or_questions: int = 0

    @property
    def total(self) -> int:
        return self.marks_each * self.count


def blueprint(class_level: int, full_marks: int, language: str) -> list[SectionPlan]:
    """Exact section plan whose marks always add up to full_marks (WB style, approximate).

    Weaker models can't reliably make marks add up from percentages, so we do the arithmetic here.
    TODO: tune proportions against official WBBSE / WBCHSE sample papers.
    """
    titles = SECTION_TITLES[language]
    short_marks = 2 if class_level <= 10 else 3
    long_marks = 3 if class_level <= 6 else 4 if class_level <= 8 else 5 if class_level >= 11 else 4

    mcq = max(2, round(full_marks * 0.18))
    very_short = max(2, round(full_marks * 0.18))
    short = max(1, round(full_marks * 0.27 / short_marks))
    rest = full_marks - mcq - very_short - short * short_marks
    while rest < long_marks and short > 1:  # small papers: make room for at least one long question
        short -= 1
        rest += short_marks
    long = max(0, rest // long_marks)
    mcq += rest - long * long_marks  # leftover marks become extra 1-mark MCQs

    plan = [
        SectionPlan(titles[0], "multiple-choice questions (type mcq)", 1, mcq),
        SectionPlan(titles[1], "very short answer / fill in the blank / true-false questions", 1, very_short,
                    extra=2),
        SectionPlan(titles[2], "short answer questions (type short)", short_marks, short),
    ]
    if long:
        plan.append(SectionPlan(titles[3], "long answer / numerical / reasoning questions (type long)",
                                long_marks, long, or_questions=(long + 1) // 2))
    assert sum(s.total for s in plan) == full_marks
    return plan


def pattern_guidance(class_level: int, full_marks: int, language: str) -> str:
    """The blueprint as prompt text. Counts are exact so the marks add up."""
    lines = [f"Follow this exact blueprint. Counted marks must total {full_marks}."]
    for i, s in enumerate(blueprint(class_level, full_marks, language), start=1):
        line = f'- Section {i} "{s.title}": {s.kind}, {s.marks_each} mark(s) each.'
        if s.extra:
            line += (f' Write {s.count + s.extra} questions and set "attempt": {s.count}'
                     f" (students answer any {s.count}).")
        else:
            line += f' Write exactly {s.count} questions, "attempt": null.'
        if s.or_questions:
            line += f' Give {s.or_questions} of them an "or_question" alternative with the same marks.'
        line += f" Counted marks: {s.marks_each} × {s.count} = {s.total}."
        lines.append(line)
    return "\n".join(lines)

