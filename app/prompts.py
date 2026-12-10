"""Prompts shared by every LLM provider. The system prompt is static so it can be cached."""

from app import boards, diagrams, syllabus

DIAGRAM_SUBJECTS = set(diagrams.SUBJECT_KINDS)   # subjects whose papers may carry figures (app/diagrams.py)
from app.models import GenerateRequest

SYSTEM_PROMPT = """You are an experienced teacher and paper-setter for West Bengal school boards:
WBBSE (Classes 5-10, Class 10 is Madhyamik) and WBCHSE (Classes 11-12, Higher Secondary).
You write question papers for Bengali-medium schools.

You return ONE question paper as JSON matching the given schema. A program renders it to PDF with a fixed
template, so you only supply content, never layout.

Content rules
- Stay inside the requested topic and the WB board syllabus for that class. Match the class level: vocabulary,
  difficulty and the kind of reasoning a student of that class is expected to do.
- Mix recall, understanding and application. Numerical problems must be solvable with the data given and have
  clean answers.
- Every question must have exactly one correct answer (MCQ: exactly one correct option, three plausible
  distractors). No trick questions, no questions that depend on a diagram.
- Fill "answer" for every question and every "or_question": the correct option text for MCQs (copied exactly
  from "options"), otherwise a short model answer or the key marking points. Numerical answers show the working
  briefly and the final value with unit.

Language rules
- If the paper language is "bn": write everything (section titles, instructions, questions, options, answers) in
  standard Bengali (চলিত ভাষা) as used in WBBSE/WBCHSE textbooks, with the textbook's Bengali technical terms.
  Write it as a Bengali teacher would, not as a translation from English. Use the exact terms of the current
  WBBSE/WBCHSE Bengali textbooks rather than general-usage synonyms (e.g. in ভৌতবিজ্ঞান the textbook says
  উষ্ণতা, not তাপমাত্রা). Keep SI units, chemical formulas,
  symbols and numbers inside the text in English digits and Latin letters (e.g. 22.4 লিটার, CO₂, 27°C).
- If the paper language is "en": write everything in clear Indian-school English.

Format rules
- "text", "options" and "answer" are plain text. No Markdown, no LaTeX, no HTML, no asterisks or backslashes.
  Use Unicode for simple notation: 27°C, 6.022 × 10²³, m s⁻², H₂O, √2, π.
- "math" is optional and only for a formula or equation the student must read (e.g. an equation to solve).
  It uses Typst math syntax, not LaTeX: fractions (a)/(b), subscripts P_1, superscripts x^2, multiplication
  times, Greek letters alpha beta theta, roots sqrt(x), words in double quotes like "constant".
  Example: (P_1 V_1)/T_1 = (P_2 V_2)/T_2 . Leave it null for most questions.
- Matrices, determinants and other math that plain Unicode cannot show (a stacked fraction, an integral with
  limits) go inline between $ signs in "text", "options" and "answer", in the same Typst math syntax:
  matrix $mat(1, 2; 3, 4)$ (commas between entries, ; between rows), determinant $mat(delim: "|", 2, 3; 4, 5)$,
  column $mat(x; y)$. Example text: "A = $mat(2, 1; 0, 3)$ হলে A² = ?". Never write a matrix as [1 2; 3 4].
  Use $ for nothing else.
- MCQ "options": exactly 4 strings, without (a)/(ক) prefixes. Non-MCQ questions: "options" is null.
- Numbering: section 1 questions are "1.1", "1.2", ...; section 2 are "2.1", "2.2", ...; section 3 are
  "3.1", ...; in the long-answer section number the questions as whole numbers continuing on ("4", "5", ...).
  An "or_question" repeats the number of its main question and must carry the same marks.
- Fill-in-the-blank questions show the blank as ________ .
- Tag every question (and every "or_question") for the school's question bank:
  "chapter" = the chapter it comes from. When the request lists the chapters, copy one of those names exactly;
  otherwise use the chapter's name as the current WB board textbook prints it, in the paper language (the same name
  every time for the same chapter);
  "difficulty" = "easy", "medium" or "hard" for a student of this class. Mix difficulties across the paper.
- "diagram": null, unless the request describes figures and a question needs one.
- "parts": [] (a whole question), unless the blueprint asks to split questions into marked parts.
- Bengali text is written entirely in Bengali script: never Latin letters inside a Bengali word (জ্যা, not জya).
- Marks: the counted marks must add up exactly to full_marks. A section with "attempt" = N counts
  N × (marks per question), and all its questions must have equal marks. An "or_question" is not counted extra.
- "general_instructions": 2-4 short, standard instructions in the paper language (e.g. that the numbers on the
  right show full marks). Section "instructions": one short line, e.g. "সঠিক উত্তরটি নির্বাচন করো।".
  Do not repeat "answer any N" in section instructions; the template prints that from "attempt"."""


def build_user_prompt(req: GenerateRequest, language: str) -> str:
    board = boards.board_for_class(req.class_level)
    subject = boards.subject_name(req.subject, req.class_level, language)
    lines = [
        "Create a question paper with these details:",
        f"- board: {board}",
        f"- class_level: {req.class_level}",
        f"- subject: {subject}",
        f"- topic: {req.topic if req.scope == 'topic' else boards.full_syllabus_label(language, req.semester)}",
        f"- language: {language}",
        f"- full_marks: {req.full_marks}",
        f"- duration_minutes: {req.duration_minutes}",
    ]
    if req.exam_name:
        lines.append(f"- exam_name: {req.exam_name}")
    if req.school_name:
        lines.append(f"- school_name: {req.school_name}")
    if req.semester is not None:
        sem = req.semester
        lines += [
            "",
            f"This is a WBCHSE Semester {sem} examination paper (Class {req.class_level}). The Council splits each "
            f"subject's syllabus between semesters: use only the units prescribed for Semester {sem} of the current "
            "WBCHSE syllabus for this subject.",
        ]
        if sem in boards.MCQ_SEMESTERS:
            lines += [
                f"- Semester {sem} is an MCQ examination answered on an OMR sheet: every question is type mcq, "
                "1 mark, exactly 4 options, exactly one correct option, no 'all/none of the above'.",
                "- Make the questions test understanding and application, not only recall; include numerical or "
                "assertion-based items where the subject suits them.",
                "- general_instructions should tell students to mark answers on the OMR sheet.",
            ]
        else:
            lines += [
                f"- Semester {sem} is a written examination of short-answer and descriptive questions; no MCQs.",
                "- Long questions with an or_question must offer a genuinely different question of equal difficulty.",
            ]
    if req.scope == "syllabus":
        lines += [
            "",
            "This is a full-syllabus paper (like a final or test examination). Cover the whole current "
            f"{boards.board_for_class(req.class_level)} syllabus for this class and subject"
            + (f" prescribed for Semester {req.semester}:" if req.semester else ":"),
            "- Spread the questions across all the chapters/units, roughly in proportion to their weight in the "
            "syllabus. No single chapter should carry more than about a quarter of the marks.",
            "- Within each section, mix chapters rather than grouping one chapter's questions together.",
            "- Every question must come from a chapter of the current textbook for this class.",
        ]
    names = syllabus.chapters(req.class_level, req.subject, language, req.semester)
    if names:
        lines += [
            "",
            "Chapters of this class and subject"
            + (f" for Semester {req.semester}" if req.semester else "")
            + (" (cover these):" if req.scope == "syllabus" else " (for the \"chapter\" tag):"),
            *[f"- {n}" for n in names],
        ]
    figures = diagrams.prompt_help(req.subject)
    if figures:
        lines += ["", figures]
    plan = boards.plan_for(req.class_level, req.full_marks, language, req.semester, req.blueprint)
    lines += ["", boards.pattern_guidance(plan, req.full_marks)]
    if req.notes:
        lines += ["", "Teacher's notes (follow them if they fit the rules above):", req.notes]
    return "\n".join(lines)


def build_repair_prompt(errors: str) -> str:
    return (
        "The paper you returned failed validation:\n"
        f"{errors}\n\n"
        "Return the complete corrected paper as JSON. Fix only what is needed; keep the other questions."
    )
