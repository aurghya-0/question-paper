"""Chapter lists (app/syllabus/*.json): complete, well-formed, and used by the prompt and the form."""

import pytest
from fastapi.testclient import TestClient

from app import boards, main, prompts, syllabus
from app.models import GenerateRequest


@pytest.mark.parametrize("class_level", range(5, 13))
def test_every_offered_subject_has_chapters(class_level):
    for subject in boards.subjects_for_class(class_level):
        e = syllabus.entry(class_level, subject)
        assert e, f"no chapter list for class {class_level} {subject}"
        assert e["basis"] in ("official", "textbook", "topics")
        names = [c["bn"] for c in e["chapters"]]
        assert names and all(n.strip() for n in names)
        semesters = {c["semester"] for c in e["chapters"]}
        expected = {None} if class_level <= 10 else set(boards.SEMESTERS_FOR_CLASS[class_level])
        assert semesters <= expected, (class_level, subject, semesters)
        if class_level >= 11:   # every semester of the year has chapters
            assert semesters == expected
        for sem in semesters:
            in_sem = [c["bn"] for c in e["chapters"] if c["semester"] == sem]
            assert len(in_sem) == len(set(in_sem)), f"duplicate chapter in class {class_level} {subject} sem {sem}"


def test_no_lists_for_subjects_the_app_does_not_offer():
    for class_level in range(5, 13):
        offered = set(boards.subjects_for_class(class_level))
        assert set(syllabus._data()[class_level]) <= offered


def test_semester_filter_and_language():
    sem3 = syllabus.chapters(12, "physics", "bn", 3)
    sem4 = syllabus.chapters(12, "physics", "bn", 4)
    assert sem3 and sem4 and not set(sem3) & set(sem4)
    assert len(syllabus.chapters(12, "physics", "bn")) == len(sem3) + len(sem4)
    assert syllabus.chapters(12, "physics", "en", 3)[0] == "Electric Charges and Fields"
    assert syllabus.chapters(10, "english", "en")[0].startswith("Father's Help")


def test_prompt_lists_the_chapters_for_tagging():
    req = GenerateRequest(class_level=10, subject="physical_science", topic="গ্যাসের আচরণ", full_marks=40)
    text = prompts.build_user_prompt(req, "bn")
    assert '(for the "chapter" tag):' in text and "- রাসায়নিক গণনা" in text


def test_syllabus_prompt_covers_only_the_semester():
    req = GenerateRequest(class_level=12, subject="physics", scope="syllabus", semester=3, full_marks=35)
    text = prompts.build_user_prompt(req, "bn")
    assert "for Semester 3 (cover these):" in text
    assert "- চলতড়িৎ" in text and "- তরঙ্গ আলোকবিজ্ঞান" not in text   # Semester 4 chapter left out


def test_syllabus_endpoint():
    c = TestClient(main.app)
    data = c.get("/api/syllabus", params={"class_level": 11, "subject": "chemistry", "semester": 2}).json()
    assert data["basis"] == "official" and data["chapters"][0] == "তাপগতিবিদ্যা"
    assert c.get("/api/syllabus", params={"class_level": 5, "subject": "physics"}).status_code == 422
    assert c.get("/api/syllabus", params={"class_level": 10, "subject": "history", "semester": 3}).status_code == 422
