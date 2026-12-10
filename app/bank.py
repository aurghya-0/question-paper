"""The shared question bank: every question from every generated paper, filed by class, subject, semester,
chapter, difficulty, type and marks, for all teachers to browse and to build new papers from (no Claude call).

Questions arrive from finished papers (add_paper) and from older stored papers (`app.manage bank-backfill`).
Who generated a question is stored but never returned to teachers.
"""

import hashlib
import json
import re
import time

from app import boards, db, diagrams

# Question types grouped the way a paper is laid out: MCQ, very short, short, long.
TYPE_GROUPS = [
    ("mcq", ("mcq",)),
    ("very_short", ("very_short", "fill_blank", "true_false", "match")),
    ("short", ("short",)),
    ("long", ("long",)),
]
GROUP_OF = {t: g for g, types in TYPE_GROUPS for t in types}
GROUP_INSTRUCTIONS = {
    "bn": {"mcq": "সঠিক উত্তরটি নির্বাচন করো।", "very_short": "একটি বাক্যে বা এক কথায় উত্তর দাও।",
           "short": "সংক্ষেপে উত্তর দাও।", "long": "প্রশ্নগুলির উত্তর দাও।"},
    "en": {"mcq": "Choose the correct answer.", "very_short": "Answer in one word or one sentence.",
           "short": "Answer briefly.", "long": "Answer the following questions."},
}
GENERAL_INSTRUCTIONS = {
    "bn": ["ডান দিকের সংখ্যাগুলি প্রশ্নের পূর্ণমান নির্দেশ করে।", "সব প্রশ্নের উত্তর নিজের ভাষায় লিখবে।"],
    "en": ["Figures in the margin indicate full marks.", "Answer all questions."],
}
MAX_BUILD_QUESTIONS = 80

_SPACES = re.compile(r"\s+")


def _fingerprint(class_level: int, subject: str, language: str, q: dict) -> str:
    norm = lambda s: _SPACES.sub(" ", (s or "").strip()).lower()   # noqa: E731
    parts = [str(class_level), subject, language, q["type"], norm(q["text"]), norm(q.get("math") or ""),
             "|".join(norm(o) for o in (q.get("options") or [])), norm(q.get("diagram") or ""),
             "|".join(f"{p.get('marks')}:{norm(p.get('text'))}" for p in (q.get("parts") or []))]
    return hashlib.sha1("\x1f".join(parts).encode()).hexdigest()


def add_paper(job_id: str, user_id: int | None, subject: str, paper: dict) -> int:
    """File every question of a finished paper (alternatives too). Returns how many were new."""
    rows = []
    for section in paper.get("sections", []):
        for q in section.get("questions", []):
            for item in (q, q.get("or_question")):
                if item:
                    rows.append(item)
    added = 0
    now = time.time()
    with db.connect() as c:
        for q in rows:
            cur = c.execute(
                "INSERT OR IGNORE INTO bank_questions (fingerprint, job_id, user_id, created_at, class_level, subject, "
                "semester, language, chapter, difficulty, type, marks, text, math, options, answer, diagram, parts) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _fingerprint(paper["class_level"], subject, paper["language"], q), job_id, user_id, now,
                    paper["class_level"], subject, paper.get("semester"), paper["language"],
                    (q.get("chapter") or "").strip(), q.get("difficulty") or "medium", q["type"], q["marks"],
                    q["text"], q.get("math"), json.dumps(q["options"], ensure_ascii=False) if q.get("options") else None,
                    q.get("answer"), q.get("diagram"),
                    json.dumps(q["parts"], ensure_ascii=False) if q.get("parts") else None,
                ),
            )
            added += cur.rowcount
    return added


def _public(row) -> dict:
    """A bank question as teachers see it (no source paper, no author)."""
    return {
        "id": row["id"], "class_level": row["class_level"], "subject": row["subject"], "semester": row["semester"],
        "language": row["language"], "chapter": row["chapter"], "difficulty": row["difficulty"],
        "type": row["type"], "group": GROUP_OF.get(row["type"], "short"), "marks": row["marks"],
        "text": row["text"], "math": row["math"],
        "options": json.loads(row["options"]) if row["options"] else None, "answer": row["answer"],
        "diagram": row["diagram"], "figure": _figure(row["diagram"]), "created_at": row["created_at"],
        "parts": json.loads(row["parts"]) if row["parts"] else [],
    }


def _figure(spec: str | None) -> dict | None:
    """Shapes for the web page (the question with its full figure, as in the answer key)."""
    if not spec:
        return None
    try:
        return diagrams.figure(spec)
    except diagrams.DiagramError:
        return None


def _where(class_level: int, subject: str, semester: int | None = None, chapter: str | None = None,
           group: str | None = None, difficulty: str | None = None, text: str | None = None):
    clauses = ["deleted = 0", "class_level = ?", "subject = ?"]
    args: list = [class_level, subject]
    if semester is not None:
        clauses.append("semester = ?"); args.append(semester)
    if chapter:
        clauses.append("chapter = ?"); args.append(chapter)
    if group:
        types = dict(TYPE_GROUPS).get(group, ())
        clauses.append(f"type IN ({', '.join('?' * len(types))})"); args += list(types)
    if difficulty:
        clauses.append("difficulty = ?"); args.append(difficulty)
    if text:
        clauses.append("(text LIKE ? OR answer LIKE ? OR chapter LIKE ?)")
        like = f"%{text.strip()}%"; args += [like, like, like]
    return " AND ".join(clauses), args


# Column sorts for the bank table (fixed SQL, never built from user input).
_LEVEL = "CASE difficulty WHEN 'easy' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END"
SORTS = {
    "chapter": "chapter, marks, id DESC",
    "marks": "marks, chapter, id DESC",
    "-marks": "marks DESC, chapter, id DESC",
    "difficulty": f"{_LEVEL}, chapter, id DESC",
    "-difficulty": f"{_LEVEL} DESC, chapter, id DESC",
    "type": "type, chapter, id DESC",
    "newest": "id DESC",
}


def search(class_level: int, subject: str, *, semester=None, chapter=None, group=None, difficulty=None, text=None,
           sort: str = "chapter", limit: int = 30, offset: int = 0) -> tuple[list[dict], int]:
    where, args = _where(class_level, subject, semester, chapter, group, difficulty, text)
    order = SORTS.get(sort, SORTS["chapter"])
    with db.connect() as c:
        total = c.execute(f"SELECT COUNT(*) FROM bank_questions WHERE {where}", args).fetchone()[0]
        rows = c.execute(
            f"SELECT * FROM bank_questions WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
            (*args, limit, offset),
        ).fetchall()
    return [_public(r) for r in rows], total


def facets(class_level: int, subject: str, semester: int | None = None) -> dict:
    """What the filters can offer for this class and subject, with counts."""
    where, args = _where(class_level, subject, semester)
    with db.connect() as c:
        chapters = c.execute(
            f"SELECT chapter, COUNT(*) n FROM bank_questions WHERE {where} GROUP BY chapter ORDER BY chapter", args
        ).fetchall()
        types = c.execute(f"SELECT type, COUNT(*) n FROM bank_questions WHERE {where} GROUP BY type", args).fetchall()
        levels = c.execute(
            f"SELECT difficulty, COUNT(*) n FROM bank_questions WHERE {where} GROUP BY difficulty", args
        ).fetchall()
    groups: dict[str, int] = {}
    for r in types:
        g = GROUP_OF.get(r["type"], "short")
        groups[g] = groups.get(g, 0) + r["n"]
    return {
        "chapters": [{"chapter": r["chapter"], "count": r["n"]} for r in chapters],
        "groups": groups,
        "difficulties": {r["difficulty"]: r["n"] for r in levels},
        "total": sum(r["n"] for r in chapters),
    }


def get_many(ids: list[int]) -> list[dict]:
    if not ids:
        return []
    with db.connect() as c:
        rows = c.execute(
            f"SELECT * FROM bank_questions WHERE deleted = 0 AND id IN ({', '.join('?' * len(ids))})", ids
        ).fetchall()
    by_id = {r["id"]: _public(r) for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def delete(question_id: int) -> bool:
    with db.connect() as c:
        return c.execute("UPDATE bank_questions SET deleted = 1 WHERE id = ? AND deleted = 0",
                         (question_id,)).rowcount == 1


def build_paper(questions: list[dict], *, duration_minutes: int, exam_name: str | None, school_name: str | None,
                font: str | None, page_size: str = "a4") -> dict:
    """A paper (as a dict for models.Paper) from chosen bank questions, laid out MCQ → very short → short → long.

    All questions must share class, subject and language; marks add up to the full marks (no "answer any")."""
    first = questions[0]
    language = first["language"]
    sections, groups = [], []
    for group, _types in TYPE_GROUPS:
        chosen = sorted((q for q in questions if q["group"] == group), key=lambda q: (q["marks"], q["chapter"]))
        if chosen:
            groups.append((group, chosen))
    titles = boards.SECTION_TITLES[language]
    next_whole = len(groups)   # long questions are numbered on from the section count, like generated papers
    for i, (group, chosen) in enumerate(groups):
        whole = group == "long" and len(groups) > 1
        items = []
        for j, q in enumerate(chosen, start=1):
            if whole:
                number = str(next_whole); next_whole += 1
            else:
                number = f"{i + 1}.{j}"
            items.append({
                "number": number, "text": q["text"], "math": q["math"], "marks": q["marks"], "type": q["type"],
                "options": q["options"], "answer": q["answer"], "chapter": q["chapter"], "diagram": q["diagram"],
                "parts": q["parts"],
                "difficulty": q["difficulty"], "or_question": None,
            })
        sections.append({"title": titles[i], "instructions": GROUP_INSTRUCTIONS[language][group], "attempt": None,
                         "questions": items})
    semesters = {q["semester"] for q in questions}
    chapters = list(dict.fromkeys(q["chapter"] for q in questions if q["chapter"]))
    topic = ", ".join(chapters[:3]) + (" ইত্যাদি" if len(chapters) > 3 and language == "bn" else
                                       " etc." if len(chapters) > 3 else "")
    return {
        "board": boards.board_for_class(first["class_level"]),
        "class_level": first["class_level"],
        "subject": boards.subject_name(first["subject"], first["class_level"], language),
        "topic": topic or ("প্রশ্নভাণ্ডার থেকে বাছাই করা প্রশ্ন" if language == "bn" else "Selected questions"),
        "language": language,
        "full_marks": sum(q["marks"] for q in questions),
        "duration_minutes": duration_minutes,
        "exam_name": exam_name, "school_name": school_name,
        "semester": semesters.pop() if len(semesters) == 1 else None,
        "font": font,
        "page_size": page_size,
        "general_instructions": GENERAL_INSTRUCTIONS[language],
        "sections": sections,
    }
