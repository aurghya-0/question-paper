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


def full_syllabus_label(language: str, semester: int | None = None) -> str:
    if semester is None:
        return FULL_SYLLABUS_LABEL[language]
    ordinal = SEMESTER_ORDINALS[language][semester]
    return f"{ordinal} সেমিস্টারের সম্পূর্ণ পাঠ্যক্রম" if language == "bn" else f"Full {ordinal} Semester syllabus"


SECTION_TITLES = {
    "bn": ["বিভাগ - ক", "বিভাগ - খ", "বিভাগ - গ", "বিভাগ - ঘ", "বিভাগ - ঙ"],
    "en": ["Group - A", "Group - B", "Group - C", "Group - D", "Group - E"],
}


# Question kinds a teacher can pick for a section: key -> (prompt description, Bengali label for the form).
QUESTION_KINDS: dict[str, tuple[str, str]] = {
    "mcq": ("multiple-choice questions (type mcq)", "বহুবিকল্পভিত্তিক (MCQ)"),
    "very_short": ("very short answer / fill in the blank / true-false questions", "অতি সংক্ষিপ্ত"),
    "short": ("short answer questions (type short)", "সংক্ষিপ্ত"),
    "long": ("long answer / descriptive / numerical questions (type long)", "রচনাধর্মী"),
}
MAX_SECTIONS = 5
MAX_QUESTIONS = 80  # all questions written, extras included; keeps one paper within one model reply


@dataclass(frozen=True)
class SectionPlan:
    title: str
    kind: str          # description for the prompt
    marks_each: int
    count: int         # questions that count towards the total
    extra: int = 0     # extra questions for "answer any N" (attempt = count)
    or_questions: int = 0
    kind_key: str = "short"  # one of QUESTION_KINDS or "mixed", shown in the form's breakdown editor
    parts: tuple[tuple[str, int], ...] = ()  # mixed sections: (kind key, count) in order
    splits: tuple[tuple[tuple[int, ...], int], ...] = ()  # split questions: (part marks or () = any split, count)

    @property
    def total(self) -> int:
        return self.marks_each * self.count


# ---------- WBCHSE semester system (Classes 11-12) ----------
# Official: notification L/PR/176/2024 (18.04.2024): Class 11 = Semesters I & II, Class 12 = III & IV;
# Sem I/III are MCQ, Sem II/IV are short-answer + descriptive; theory 40 marks per semester for project-based
# subjects (Theory 80 + Project 20) and 35 for practical-based ones (Theory 70 + Practical 30); Sem II/IV 2 hours.
# Sem I/III duration 1 h 30 min per the official Semester III routine for HS 2027 (L/PR/242/2026).
# NOT official (no Council source found): which subject is practical- vs project-based (third-party guides) and
# the question mix inside Sem II/IV (WRITTEN_SEMESTER_PLAN below). Check both against the Council's model papers.

SEMESTERS_FOR_CLASS = {11: (1, 2), 12: (3, 4)}
MCQ_SEMESTERS = {1, 3}
PRACTICAL_SUBJECTS = {"physics", "chemistry", "biology", "geography", "computer_science"}
SEMESTER_ORDINALS = {
    "bn": {1: "প্রথম", 2: "দ্বিতীয়", 3: "তৃতীয়", 4: "চতুর্থ"},
    "en": {1: "First", 2: "Second", 3: "Third", 4: "Fourth"},
}

# Sem II/IV sections by theory marks: (marks per question, questions, how many get an "or_question").
WRITTEN_SEMESTER_PLAN: dict[int, list[tuple[int, int, int]]] = {
    40: [(2, 8, 0), (3, 3, 0), (5, 3, 2)],   # 16 + 9 + 15
    35: [(2, 7, 0), (3, 2, 0), (5, 3, 2)],   # 14 + 6 + 15
}


def semester_theory_marks(subject: str) -> int:
    return 35 if subject in PRACTICAL_SUBJECTS else 40


def semester_minutes(semester: int) -> int:
    return 90 if semester in MCQ_SEMESTERS else 120


def semester_label(semester: int, language: str) -> str:
    ordinal = SEMESTER_ORDINALS[language][semester]
    return f"{ordinal} সেমিস্টার" if language == "bn" else f"{ordinal} Semester"


def _written_rows(full_marks: int) -> list[tuple[int, int, int]]:
    """Fallback Sem II/IV mix for totals not in WRITTEN_SEMESTER_PLAN: ~40% 2-mark, the rest 5-mark (+3-mark)."""
    short = max(1, round(full_marks * 0.4 / 2))
    long, rem = divmod(full_marks - 2 * short, 5)
    three = 0
    if rem in (2, 4):
        short += rem // 2
    elif rem == 3:
        three = 1
    elif rem == 1 and long:          # 5 + 1 = 3 + 3
        long, three = long - 1, 2
    elif rem == 1:
        short, three = short - 1, 1  # 2 + 1 = 3
    rows = [(2, short, 0), (3, three, 0), (5, long, (long + 1) // 2)]
    return [r for r in rows if r[1] > 0]


def _semester_blueprint(semester: int, full_marks: int, language: str) -> list[SectionPlan]:
    titles = SECTION_TITLES[language]
    if semester in MCQ_SEMESTERS:
        return [SectionPlan(titles[0], "multiple-choice questions (type mcq) for an OMR answer sheet", 1, full_marks,
                            kind_key="mcq")]
    rows = WRITTEN_SEMESTER_PLAN.get(full_marks) or _written_rows(full_marks)
    kinds = [
        "short answer questions (type short), answered in two or three sentences",
        "descriptive questions (type long) needing a short explanation, derivation or worked example",
        "long descriptive / analytical / numerical questions (type long)",
    ]
    return [
        SectionPlan(titles[i], kinds[min(i, 2)], marks, count, or_questions=ors,
                    kind_key="short" if marks <= 2 else "long")
        for i, (marks, count, ors) in enumerate(rows)
    ]


def blueprint(class_level: int, full_marks: int, language: str, semester: int | None = None) -> list[SectionPlan]:
    """Exact section plan whose marks always add up to full_marks (WB style, approximate).

    Weaker models can't reliably make marks add up from percentages, so we do the arithmetic here.
    TODO: tune proportions against official WBBSE / WBCHSE sample papers.
    """
    if semester is not None:
        plan = _semester_blueprint(semester, full_marks, language)
        assert sum(s.total for s in plan) == full_marks, (semester, full_marks)
        return plan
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
        SectionPlan(titles[0], "multiple-choice questions (type mcq)", 1, mcq, kind_key="mcq"),
        SectionPlan(titles[1], "very short answer / fill in the blank / true-false questions", 1, very_short,
                    extra=2, kind_key="very_short"),
        SectionPlan(titles[2], "short answer questions (type short)", short_marks, short, kind_key="short"),
    ]
    if long:
        plan.append(SectionPlan(titles[3], "long answer / numerical / reasoning questions (type long)",
                                long_marks, long, or_questions=(long + 1) // 2, kind_key="long"))
    assert sum(s.total for s in plan) == full_marks
    return plan


def plan_from_specs(specs, language: str) -> list[SectionPlan]:
    """A teacher's own breakdown (from the form) as section plans. Specs have kind, marks_each, count, extra,
    or_questions (see models.SectionSpec); titles follow the board style by position."""
    titles = SECTION_TITLES[language]
    plans = []
    for i, s in enumerate(specs):
        if s.kind == "mixed":
            parts = tuple((p.kind, p.count) for p in s.parts)
            desc = "a mix of " + " and ".join(f"{n} {QUESTION_KINDS[k][0]}" for k, n in parts)
            plans.append(SectionPlan(titles[i], desc, s.marks_each, s.count, 0, 0, "mixed", parts))
        else:
            splits = tuple((tuple(sp.marks), sp.count) for sp in (s.splits or []))
            plans.append(SectionPlan(titles[i], QUESTION_KINDS[s.kind][0], s.marks_each, s.count, s.extra,
                                     s.or_questions, s.kind, splits=splits))
    return plans


def split_problems(plan: list[SectionPlan], sections: list[dict]) -> list[str]:
    """Does each section split as many questions, in the asked patterns, as the teacher chose?"""
    problems = []
    for p, s in zip(plan, sections):
        if not p.splits:
            continue
        got = [tuple(part.get("marks") for part in q.get("parts") or []) for q in s.get("questions", [])
               if isinstance(q, dict) and q.get("parts")]
        for marks, want in p.splits:
            if marks:
                have = sum(1 for g in got if g == marks)
                if have != want:
                    problems.append(f"{p.title}: needs {want} question(s) split {'+'.join(map(str, marks))}, has {have}")
        total = sum(n for _, n in p.splits)
        if len(got) != total:
            problems.append(f"{p.title}: needs {total} split question(s) in all, has {len(got)}")
    return problems


# Question "type" values the model may use for each kind (very short covers its sub-forms).
TYPES_FOR_KIND = {
    "mcq": ("mcq",),
    "very_short": ("very_short", "fill_blank", "true_false", "match"),
    "short": ("short",),
    "long": ("long",),
}


def mixed_part_problems(plan: list[SectionPlan], sections: list[dict]) -> list[str]:
    """For mixed sections: does each part have the planned number of questions of its type?"""
    problems = []
    for p, s in zip(plan, sections):
        if not p.parts:
            continue
        types = [q.get("type") for q in s.get("questions", []) if isinstance(q, dict)]
        for kind, want in p.parts:
            got = sum(t in TYPES_FOR_KIND[kind] for t in types)
            if got != want:
                problems.append(f'{p.title}: needs {want} question(s) of type {"/".join(TYPES_FOR_KIND[kind])}, '
                                f"has {got}")
    return problems


def plan_for(class_level: int, full_marks: int, language: str, semester: int | None = None,
             specs=None) -> list[SectionPlan]:
    """The breakdown a paper must follow: the teacher's own if given, else the default blueprint."""
    return plan_from_specs(specs, language) if specs else blueprint(class_level, full_marks, language, semester)


def pattern_guidance(plan: list[SectionPlan], full_marks: int) -> str:
    """The breakdown as prompt text. Counts are exact so the marks add up."""
    lines = [f"Follow this exact blueprint. Counted marks must total {full_marks}."]
    for i, s in enumerate(plan, start=1):
        line = f'- Section {i} "{s.title}": {s.kind}, {s.marks_each} mark(s) each.'
        if s.parts:
            order = ", then ".join(f"{n} of {QUESTION_KINDS[k][0]}" for k, n in s.parts)
            line += (f' Write exactly {s.count} questions in this order: {order}; number them on continuously in '
                     'one sequence. "attempt": null. Its "instructions" line covers every type in it (e.g. '
                     '"সঠিক উত্তরটি নির্বাচন করো / এক কথায় উত্তর দাও।").')
        elif s.extra:
            line += (f' Write {s.count + s.extra} questions and set "attempt": {s.count}'
                     f" (students answer any {s.count}).")
        else:
            line += f' Write exactly {s.count} questions, "attempt": null.'
        if s.or_questions:
            line += f' Give {s.or_questions} of them an "or_question" alternative with the same marks.'
        if s.splits:
            asks = [f"{n} into parts of {'+'.join(map(str, m))} marks (in that order)" if m
                    else f"{n} into 2-3 parts of your choosing" for m, n in s.splits]
            total = sum(n for _, n in s.splits)
            line += (f" Split exactly {total} of these questions into marked parts: {'; '.join(asks)}. A split "
                     'question has "parts" (each with text, marks, answer); its own "text" is a short stem or the '
                     'shared context, its "marks" the total, its "answer" null. All other questions have "parts": []. '
                     'An or_question may be split the same way or be whole.')
        line += f" Counted marks: {s.marks_each} × {s.count} = {s.total}."
        lines.append(line)
    return "\n".join(lines)

