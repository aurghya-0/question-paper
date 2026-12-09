"""Generate one paper end to end from the command line (calls the configured LLM: costs money).

    python scripts/generate.py 10 physical_science "গ্যাসের আচরণ" --marks 40 --minutes 90
    python scripts/generate.py 10 physical_science --syllabus --marks 90 --minutes 195
    python scripts/generate.py 12 physics --syllabus --semester 3
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import jobs  # noqa: E402
from app.llm import factory  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.models import GenerateRequest  # noqa: E402
from app.pricing import estimate_cost  # noqa: E402
from app.render import render_paper  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

ap = argparse.ArgumentParser()
ap.add_argument("class_level", type=int)
ap.add_argument("subject", help="subject key from app/boards.py, e.g. physical_science")
ap.add_argument("topic", nargs="?", help="omit with --syllabus")
ap.add_argument("--syllabus", action="store_true", help="questions from the full syllabus")
ap.add_argument("--semester", type=int, choices=[1, 2, 3, 4], help="WBCHSE semester (Class 11: 1-2, Class 12: 3-4)")
ap.add_argument("--marks", type=int, default=40)
ap.add_argument("--minutes", type=int, default=90)
ap.add_argument("--language", choices=["bn", "en"])
ap.add_argument("--school")
ap.add_argument("--exam")
ap.add_argument("--notes")
a = ap.parse_args()

req = GenerateRequest(
    class_level=a.class_level, subject=a.subject, topic=a.topic, scope="syllabus" if a.syllabus else "topic", semester=a.semester, full_marks=a.marks,
    duration_minutes=a.minutes, language=a.language, school_name=a.school, exam_name=a.exam, notes=a.notes,
)
gen = factory.get_generator()
print(f"generator: {gen.name}")
result = asyncio.run(gen.generate(req))
paper = result.paper
job_id, job_dir = jobs.new_job_dir()
for mode, pdf in render_paper(paper, job_dir).items():
    print(f"{mode}: {pdf}")
print(f"questions: {sum(len(s.questions) for s in paper.sections)}, json: {job_dir / 'paper.json'}")
cost = estimate_cost(result.usage, get_settings())
print(f"approx. cost: US${cost['usd']:.4f} (about Rs {cost['inr']:.2f}), "
      f"{cost['input_tokens']} input / {cost['output_tokens']} output tokens, {cost['api_calls']} call(s)")
