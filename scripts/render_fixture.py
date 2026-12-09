"""Render a fixture JSON to PDFs for eyeballing the template.

    python scripts/render_fixture.py tests/fixtures/sample_paper_bn.json
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models import Paper  # noqa: E402
from app.render import render_paper  # noqa: E402

for arg in sys.argv[1:] or ["tests/fixtures/sample_paper_bn.json"]:
    src = Path(arg)
    paper = Paper.model_validate(json.loads(src.read_text(encoding="utf-8")))
    out_dir = Path("output") / "preview" / src.stem
    for mode, pdf in render_paper(paper, out_dir).items():
        print(f"{mode}: {pdf}")
