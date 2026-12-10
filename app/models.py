"""Data contract shared by the API, both LLM adapters and the Typst template.

If you change a field here, update in the same change: templates/paper.typ,
tests/fixtures/*.json and the prompt.
"""

import re
from typing import Literal

from app import diagrams
from pydantic import BaseModel, Field, model_validator

from app.boards import (
    BOARD_CLASSES,
    MAX_QUESTIONS,
    MAX_SECTIONS,
    SEMESTERS_FOR_CLASS,
    semester_minutes,
    semester_theory_marks,
    subjects_for_class,
)

_FILLER = re.compile(r"[\s.…_\-–—?!,;:'\"()\[\]/]+")


def _is_placeholder(s: str, min_chars: int) -> bool:
    """True for '', '...', '…', '____' and similar: text with fewer than min_chars real characters."""
    return len(_FILLER.sub("", s)) < min_chars


PageSize = Literal["a4", "a5", "b5"]

QuestionType = Literal["mcq", "very_short", "short", "long", "fill_blank", "true_false", "match"]


class QuestionPart(BaseModel):
    # One marked part of a split question, printed (ক)/(খ)/(গ) or (a)/(b)/(c) by the template. Plain fields only
    # (nothing nullable) to keep the Claude schema small.
    text: str
    marks: int = Field(ge=1, le=20)
    answer: str = ""


MIN_PARTS, MAX_PARTS = 2, 4
SPLITTABLE_TYPES = {"short", "long"}


class QuestionBody(BaseModel):
    # One question. Text is plain text (no markup) except inline Typst math between $ signs (matrices);
    # a displayed formula goes in `math` as Typst math syntax.

    number: str = Field(description='Display number, e.g. "1.1", "2", "5(ক)"')
    text: str
    math: str | None = Field(default=None, description="Typst math or null")
    marks: int = Field(ge=1, le=20)
    type: QuestionType
    options: list[str] | None = Field(default=None, description="MCQ: 4 options, no prefixes")
    answer: str | None = Field(default=None, description="For the answer key")
    # For the question bank. Short descriptions on purpose: the schema sent to Claude must stay small.
    chapter: str = Field(default="", description="Textbook chapter")
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    diagram: str | None = Field(default=None, description="Figure spec or null")
    # A split question: its marked parts (empty when whole). `text` is then the stem (may be short), `marks` the total.
    parts: list[QuestionPart] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_options(self) -> "QuestionBody":
        n = self.number
        if _is_placeholder(self.text, min_chars=3):
            raise ValueError(f"Question {n}: question text is empty or a placeholder")
        if self.answer is not None and _is_placeholder(self.answer, min_chars=1):
            raise ValueError(f"Question {n}: answer is empty or a placeholder")
        if self.diagram is not None:
            self.diagram = self.diagram.strip() or None
        if self.diagram:
            try:
                diagrams.figure(self.diagram)
            except diagrams.DiagramError as e:
                raise ValueError(f"Question {n}: diagram {self.diagram!r}: {e}") from None
        if self.parts:
            if self.type not in SPLITTABLE_TYPES:
                raise ValueError(f"Question {n}: only short and long questions can be split into parts")
            if not MIN_PARTS <= len(self.parts) <= MAX_PARTS:
                raise ValueError(f"Question {n}: a split question has {MIN_PARTS}-{MAX_PARTS} parts")
            if sum(p.marks for p in self.parts) != self.marks:
                raise ValueError(f"Question {n}: its parts' marks ({'+'.join(str(p.marks) for p in self.parts)}) "
                                 f"must add up to the question's marks ({self.marks})")
            for i, part in enumerate(self.parts, start=1):
                if _is_placeholder(part.text, min_chars=3):
                    raise ValueError(f"Question {n}: part {i} text is empty or a placeholder")
        if self.type == "mcq":
            if not self.options or len(self.options) != 4:
                raise ValueError(f"Question {n}: MCQ needs exactly 4 options")
            if any(_is_placeholder(o, min_chars=1) for o in self.options):
                raise ValueError(f"Question {n}: an MCQ option is empty or a placeholder")
            if len({o.strip() for o in self.options}) != 4:
                raise ValueError(f"Question {n}: MCQ options must all be different")
            if self.answer is not None and self.answer.strip() not in {o.strip() for o in self.options}:
                raise ValueError(f"Question {n}: MCQ answer must be copied exactly from one of the options")
        elif self.options:
            raise ValueError(f"Question {n}: only MCQs may have options")
        return self


class Question(QuestionBody):
    or_question: QuestionBody | None = Field(
        default=None, description='Alternative question ("অথবা" / "OR"); must carry the same marks'
    )

    @model_validator(mode="after")
    def _check_alternative(self) -> "Question":
        if self.or_question and self.or_question.marks != self.marks:
            raise ValueError(f"Question {self.number}: OR alternative must have the same marks")
        return self


class Section(BaseModel):
    title: str = Field(description='e.g. "বিভাগ - ক" or "Group - A"')
    instructions: str | None = None
    attempt: int | None = Field(
        default=None, ge=1, description="If set: students answer any N questions of this section (all same marks)"
    )
    questions: list[Question] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_attempt(self) -> "Section":
        if self.attempt is not None:
            if self.attempt > len(self.questions):
                raise ValueError(f"{self.title}: attempt={self.attempt} exceeds question count")
            if len({q.marks for q in self.questions}) != 1:
                raise ValueError(f"{self.title}: 'answer any N' sections need equal marks per question")
        return self

    @property
    def counted_marks(self) -> int:
        if self.attempt is not None:
            return self.attempt * self.questions[0].marks
        return sum(q.marks for q in self.questions)


# The part of a paper the model writes: instructions and sections. This (not Paper) is the structured-output
# schema sent to Claude; header facts are attached by the server (rule 6). Keep it small: Anthropic rejects schemas
# that are "too complex". Docstrings and Field descriptions on these models go into that schema, so keep them short
# (the system prompt explains the fields) and write longer notes as comments.
class PaperContent(BaseModel):

    general_instructions: list[str] = Field(default_factory=list)
    sections: list[Section] = Field(min_length=1)


class Paper(BaseModel):
    board: Literal["WBBSE", "WBCHSE"]
    class_level: int = Field(ge=5, le=12)
    subject: str = Field(description="Subject name as printed on the paper, in the paper's language")
    topic: str
    language: Literal["bn", "en"]
    full_marks: int = Field(ge=5, le=100)
    duration_minutes: int = Field(ge=15, le=240)
    exam_name: str | None = Field(default=None, description='e.g. "প্রথম পর্যায়ক্রমিক মূল্যায়ন"')
    school_name: str | None = None
    semester: int | None = Field(default=None, description="WBCHSE semester 1-4 (Classes 11-12 only), else null")
    font: Literal["sans", "serif"] | None = Field(
        default=None, description="Paper typeface; null = sans for Bengali papers, serif for English ones"
    )
    page_size: PageSize = Field(default="a4", description="a4, or a5 / b5 (ISO) with smaller text")
    general_instructions: list[str] = Field(default_factory=list)
    sections: list[Section] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_paper(self) -> "Paper":
        if self.class_level not in BOARD_CLASSES[self.board]:
            raise ValueError(f"Class {self.class_level} does not belong to {self.board}")
        if self.semester is not None and self.semester not in SEMESTERS_FOR_CLASS.get(self.class_level, ()):
            raise ValueError(f"Semester {self.semester} does not belong to class {self.class_level}")
        total = sum(s.counted_marks for s in self.sections)
        if total != self.full_marks:
            raise ValueError(f"Section marks add up to {total}, but full_marks is {self.full_marks}")
        return self


SingleKind = Literal["mcq", "very_short", "short", "long"]


class SectionPart(BaseModel):
    """One question type inside a mixed section, e.g. 6 MCQs."""

    kind: SingleKind
    count: int = Field(ge=1, le=60)


class SplitSpec(BaseModel):
    """How some questions of a section are split into marked parts: e.g. marks [1, 2, 2], count 2. An empty `marks`
    list means "split any way" (2-3 parts, the model chooses)."""

    marks: list[int] = Field(default_factory=list, max_length=MAX_PARTS)
    count: int = Field(ge=1, le=60)


class SectionSpec(BaseModel):
    """One section of a teacher's own marks breakdown (the form's breakdown editor).

    kind "mixed" combines question types of the same marks in one section (e.g. 1-mark MCQs and very short
    answers): `parts` lists them in order and `count` is their total. Mixed sections have no "answer any" extras
    and no অথবা alternatives, so every question counts."""

    kind: Literal["mcq", "very_short", "short", "long", "mixed"]
    marks_each: int = Field(ge=1, le=20)
    count: int = Field(ge=1, le=60, description="Questions that count towards the total")
    extra: int = Field(default=0, ge=0, le=10, description='Extra questions, so students "answer any <count>"')
    or_questions: int = Field(default=0, ge=0, le=60, description='How many questions get an "অথবা" alternative')
    parts: list[SectionPart] | None = Field(default=None, max_length=4, description='Only for kind "mixed"')
    splits: list[SplitSpec] | None = Field(default=None, max_length=4,
                                           description="Short/long sections: how many questions are split into parts")

    @model_validator(mode="after")
    def _check(self) -> "SectionSpec":
        if self.or_questions > self.count + self.extra:
            raise ValueError("or_questions cannot exceed the number of questions in the section")
        if self.kind == "mixed":
            if not self.parts or len(self.parts) < 2:
                raise ValueError("A mixed section needs at least two question types")
            if len({p.kind for p in self.parts}) != len(self.parts):
                raise ValueError("Each question type can appear only once in a mixed section")
            if sum(p.count for p in self.parts) != self.count:
                raise ValueError("A mixed section's count must equal the sum of its parts")
            if self.extra or self.or_questions:
                raise ValueError('A mixed section cannot have "answer any" extras or অথবা alternatives')
        elif self.parts:
            raise ValueError('parts are only for kind "mixed"')
        if self.splits:
            if self.kind not in SPLITTABLE_TYPES:
                raise ValueError("Only short and long sections can have split questions")
            if self.marks_each < 2:
                raise ValueError("A split question needs at least 2 marks")
            for sp in self.splits:
                if sp.marks and (not MIN_PARTS <= len(sp.marks) <= MAX_PARTS or min(sp.marks) < 1
                                 or sum(sp.marks) != self.marks_each):
                    raise ValueError(f"Split {'+'.join(map(str, sp.marks))} must have {MIN_PARTS}-{MAX_PARTS} parts "
                                     f"adding up to {self.marks_each}")
            if sum(sp.count for sp in self.splits) > self.count + self.extra:
                raise ValueError("More split questions than questions in the section")
        return self


class GenerateRequest(BaseModel):
    """What the user submits from the form."""

    class_level: int = Field(ge=5, le=12)
    subject: str = Field(description="Subject key from boards.py, e.g. 'physical_science'")
    scope: Literal["topic", "syllabus"] = Field(
        default="topic", description="'topic': questions from `topic` only; 'syllabus': the whole class syllabus"
    )
    topic: str | None = Field(default=None, max_length=600, description="Required when scope is 'topic'")
    language: Literal["bn", "en"] | None = Field(
        default=None, description="Defaults to Bengali, or English for English-language subjects"
    )
    semester: int | None = Field(
        default=None,
        description="WBCHSE semester: 1 or 2 for Class 11, 3 or 4 for Class 12. Sets full marks and time by the "
        "Council's rules. Null = a school's own test with the marks and time given here.",
    )
    full_marks: int = Field(default=40, ge=10, le=100)
    duration_minutes: int = Field(default=90, ge=15, le=240)
    exam_name: str | None = Field(default=None, max_length=120)
    school_name: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=500, description="Extra wishes, e.g. 'more MCQs'")
    blueprint: list[SectionSpec] | None = Field(
        default=None, max_length=MAX_SECTIONS,
        description="The teacher's own marks breakdown; must add up to full marks. Null = the default for "
        "this class/semester (GET /api/blueprint).",
    )
    include_answer_key: bool = True
    font: Literal["sans", "serif"] | None = Field(
        default=None, description="'sans' = Noto Sans Bengali, 'serif' = Noto Serif Bengali; null = by language"
    )
    page_size: PageSize = Field(default="a4", description="a4, or the smaller a5 / b5 with smaller text")

    @model_validator(mode="after")
    def _check_subject(self) -> "GenerateRequest":
        if self.subject not in subjects_for_class(self.class_level):
            raise ValueError(f"Subject '{self.subject}' is not offered for class {self.class_level}")
        if self.semester is not None:
            allowed = SEMESTERS_FOR_CLASS.get(self.class_level, ())
            if self.semester not in allowed:
                raise ValueError(
                    f"Semester {self.semester} is not valid for class {self.class_level}"
                    + (f" (use {allowed[0]} or {allowed[1]})" if allowed else " (semesters are for Classes 11-12)")
                )
            # The Council fixes theory marks and time for semester papers; the form's values are ignored.
            self.full_marks = semester_theory_marks(self.subject)
            self.duration_minutes = semester_minutes(self.semester)
        if self.blueprint:
            total = sum(s.marks_each * s.count for s in self.blueprint)
            if total != self.full_marks:
                raise ValueError(f"The breakdown adds up to {total} marks, but full marks is {self.full_marks}")
            questions = sum(s.count + s.extra for s in self.blueprint)
            if questions > MAX_QUESTIONS:
                raise ValueError(f"The breakdown has {questions} questions; the most a paper can have is {MAX_QUESTIONS}")
        else:
            self.blueprint = None
        self.topic = (self.topic or "").strip() or None
        if self.scope == "topic" and (self.topic is None or len(self.topic) < 2):
            raise ValueError("A topic is required unless the paper covers the full syllabus")
        if self.scope == "syllabus":
            self.topic = None
        return self
